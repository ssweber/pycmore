"""The pictures from files: one that does not change, one for each state of a tag, and a button.

`picture` keeps the shape of a picture and never makes it larger, unless the call names a larger size.
C-more 9.03 draws a picture at its own size pixel by pixel. It also reduces a picture well, and it
leaves out one color, which `picture` uses for the clear pixels.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, fields, replace
from enum import IntEnum
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Self, Unpack

from .. import _blocks
from .._calls import NO_RECT, Call, Common, adds
from .._draw import Face, ShownPicture, picture_room, text_lines
from .._images import (
    MAX_SIDE,
    Color,
    Picture,
    PictureFile,
    color_number,
    decode_file,
    drawn_size,
    held_files,
    placed,
    resampled,
)
from .._object import ProjectContents, StyledObject, ValueStyle, Visibility, get_field, with_fields
from .._palette import PALETTE
from .._records import Property
from .._rect import Rect
from .._schema import (
    COMPARED,
    DISCRETE,
    EFFECT,
    END,
    FRAME_TYPE,
    LABEL,
    NAME,
    ON_OFF,
    PASSWORD,
    UNKNOWN,
    VISIBILITY,
    WHOLE_NUMBERS,
    ActionName,
    Alignment,
    Each,
    Frame,
    Int,
    One,
    PictureRef,
    Prop,
    Rule,
    TagRef,
    TagTypes,
    choice,
    group,
    rows,
    tag_row,
)
from .._sizes import TOUCH
from .._values import cut, plain_keys, shown
from .._warned import NAME as OBJECT
from .._warned import Flaw
from .buttons import ACTION, PRESS, PushButton, _Button, _set_action, _set_lamp
from .shapes import Angle

if TYPE_CHECKING:
    from .._settings import PictureButtonSettings, PictureSettings
    from ..themes import Theme

__all__ = [
    "AnimationBitmap",
    "BitmapButton",
    "DynamicBitmap",
    "Image",
    "MultiStateBitmap",
    "OtherValue",
    "StaticBitmap",
    "picture",
    "picture_button",
]

NO_COLOR = 255
"""The back color of an object that shows the area below it."""
_GRAY = 12  # C-more fills an object with this color if the file has no back color.
_WHITE = (255, 255, 255)
# C-more 9.03 reduces a picture itself, also one of 2048 x 2048 pixels. pycmore reduces a file with a
# longer side than this before it stores the picture, so that the project stays small.
_LONGEST = 512
_MOST_STATES = 0x7FFF  # The count is a signed 16-bit number.
_MOST_MICRO_STATES = 17
_NUMBER_TYPE = 0x26A2
_PATH = "Pass the path of a PNG or BMP file."


class OtherValue(IntEnum):
    """What a `MultiStateBitmap` shows while its tag has a value that is not in `values`."""

    ERROR_MESSAGE = 0
    NOTHING = 1
    LAST_PICTURE = 2


@dataclass(frozen=True)
class _BackColor(Int):
    """A color of the palette, or `NO_COLOR`."""

    @property
    def accepts(self) -> str:
        return f"{super().accepts[:-1]}, or {NO_COLOR} for no color."

    def check(self, value: object) -> str | None:
        if type(value) is int and value == NO_COLOR:
            return None
        problem = super().check(value)
        return problem and f"{problem[:-1]}, or {NO_COLOR} for no color."


@dataclass(frozen=True)
class _Rgb(Rule):
    """A color with its red, green and blue. The file holds it as one number."""

    @property
    def accepts(self) -> str:
        return "It takes the red, green and blue of a color as one number."

    def check(self, value: object) -> str | None:
        parts = value if isinstance(value, tuple) else ()
        if len(parts) == 3 and all(type(part) is int and 0 <= part <= 255 for part in parts):
            return None
        return "Pass the red, green and blue of a color, such as (255, 0, 255)."

    def encode(self, value: Any) -> int:
        return color_number(value)

    def decode(self, stored: Any) -> Any:
        if type(stored) is not int or not 0 <= stored <= 0xFFFFFF:
            return UNKNOWN
        return stored & 0xFF, stored >> 8 & 0xFF, stored >> 16


_BACK_COLOR = _BackColor(0, 127)
_PICTURE = PictureRef()
_RGB = _Rgb()
_INTEGER = TagTypes(
    COMPARED.types - DISCRETE.types,
    "Pass a tag that holds a whole number. For a Discrete tag, pass on= and off= to picture, and not "
    "states=.",
)


@dataclass(frozen=True)
class Source:
    """The files that `picture` got. The object keeps them as they are, with their clear pixels.

    `enlarge` is True if the call names a size, so that a picture can be larger than its file.

    The picture of an object can have another size than its file, and be mixed with the color below it. To give
    the object another size, change its `rect` and set the fields that `picture` decides to None. Then
    `Theme.style` makes the picture from the file again::

        fields = ("picture", "stretch", "keep_ratio", "transparent", "transparent_color")
        obj = theme.style(replace(obj, rect=rect, **dict.fromkeys(fields)), "page")

    A `MultiStateBitmap` has `pictures` and `transparent_colors` in place of the first and the last
    field. A `DynamicBitmap` and a `BitmapButton` have all of them in `on` and in `off`.
    """

    files: tuple[PictureFile, ...]
    enlarge: bool = False


@dataclass(frozen=True)
class Image:
    """A picture and how an object shows it.

    `back_color` is a number of the palette, or 255 for no color. With `stretch`, C-more makes the
    picture as large as the object. With `keep_ratio` too, it keeps the shape of the picture and puts
    it in the middle. Without `stretch`, the picture has its own size, and C-more cuts off what does
    not fit. With `transparent`, C-more does not draw the pixels with the color
    `transparent_color`, a tuple of red, green and blue. Set both. Without a color, the simulators of
    the EA9 editor 6.80 and of C-more 9.03 left out white, and `read_ea9` returns white for such a picture.
    """

    picture: Picture | None = None
    back_color: int | None = None
    stretch: bool | None = None
    keep_ratio: bool | None = None
    transparent: bool | None = None
    transparent_color: Color | None = None

    def for_micro(self) -> Image:
        """Return the image as C-more Micro needs it, with False for each flag that is not set.

        EA1-PGM stretches a picture and leaves out white, unless the file says that it must not. It also stretches
        a picture if only `stretch` is False.
        """
        if self.picture is None:
            return self
        stretch = bool(self.stretch)
        return replace(
            self,
            stretch=stretch,
            keep_ratio=stretch and bool(self.keep_ratio),
            transparent=bool(self.transparent),
        )

    def from_micro(self) -> Image:
        """Return the image without the settings that change nothing on a C-more Micro."""
        if self.picture is None:
            return Image(back_color=self.back_color)
        # EA1-PGM also stretches a picture if only `keep_ratio` is True.
        return replace(self, stretch=True) if self.keep_ratio else self

    def file(
        self, width: int, height: int, alignment: Alignment | None, *, smooth: bool
    ) -> PictureFile:
        """Return the picture as a file that looks the same in a room of *width* x *height* pixels.

        `picture` keeps the shape of a file and fills the room with it. So a picture that fills the room in its own
        shape stays as it is. Any other one gets the size of the room, with clear pixels around it.

        C-more 9.03 mixes the pixels of a picture that it reduces, and C-more Micro leaves some of them out.
        *smooth* is True for the first way.
        """
        if self.picture is None:
            return PictureFile(width, height, bytes(3 * width * height), bytes(width * height))
        color = (self.transparent_color or _WHITE) if self.transparent else None
        shown = replace(self.picture, transparent=color)
        if self.stretch and self.keep_ratio:
            return placed(shown, shown.width, shown.height, (0, 0))
        if self.stretch and smooth:
            return placed(shown, shown.width, shown.height, (0, 0)).resized(width, height)
        if self.stretch:
            shown = resampled(shown, width, height)
        column, row = divmod(Alignment.CENTER if alignment is None else alignment, 3)[::-1]
        at = int((width - shown.width) * column / 2), int((height - shown.height) * row / 2)
        return placed(shown, width, height, at)

    def problems(self, *, white: bool = False) -> Iterator[tuple[str, str]]:
        """Yield each field that does not work with the others, and the rest of a sentence about it.

        *white* is True for a type that leaves out white if it has no `transparent_color`.
        """
        # `ignored` does not name the first two cases, because the EA9 editor writes them too.
        if self.picture is None:
            for name in _SHOWN:
                if (value := getattr(self, name)) is not None and value is not False:
                    yield (
                        name,
                        f"is {shown(value)}. It has no effect, because there is no picture. Set the "
                        f"picture, or remove {name}.",
                    )
            return
        if self.keep_ratio and not self.stretch:
            yield (
                "keep_ratio",
                "is True. It has no effect, because the picture is not stretched. Set stretch to "
                "True, or remove keep_ratio.",
            )
        if self.transparent and self.transparent_color is None and not white:
            yield (
                "transparent",
                "is True, and the transparent color is not set. C-more leaves out white then. "
                "Set the transparent color to (255, 255, 255) for that, or to another color.",
            )

    def ignored(self) -> dict[str, str]:
        """Return the fields that have no effect, as `StyledObject.ignored` does."""
        if self.transparent or self.picture is None:
            return {}
        return {
            "transparent_color": "transparent is not True. Set transparent to True, or remove "
            "transparent_color."
        }

    def shown(self, alignment: int | None = None, angle: int | None = None) -> ShownPicture | None:
        """Return what the preview draws, or None if there is no picture."""
        if self.picture is None:
            return None
        clear = (self.transparent_color or _WHITE) if self.transparent else None
        return ShownPicture(
            replace(self.picture, transparent=clear),
            bool(self.stretch),
            bool(self.keep_ratio),
            Alignment.CENTER if alignment is None else Alignment(alignment),
            angle or 0,
        )

    def face(self, *, micro: bool, **options: Any) -> Face:
        """Return the face of an object that shows this picture. Without a back color, C-more Micro fills nothing."""
        clear = self.back_color == NO_COLOR or (micro and self.back_color is None)
        return Face(
            text_lines("", None),
            ValueStyle(back_color=None if clear else self.back_color),
            empty=None if clear else _GRAY,
            picture=self.shown(**options),
        )


def _rgb(number: int) -> Color:
    """Return the red, green and blue of color *number* of the palette."""
    red, green, blue = bytes.fromhex(PALETTE[number])
    return red, green, blue


def _plural(count: int, noun: str) -> str:
    return noun if count == 1 else f"{noun}s"


def _around(obj: _Bitmap, height: int = 1000) -> tuple[int, int]:
    """Return how much of the width and the height of *obj* its frame and its label take.

    On a C-more Micro, a label of several lines takes more of an object with a larger *height*.
    """
    frame, label, micro = obj.shown_frame(), obj.shown_label(), obj.micro
    whole = Rect(0, 0, 1000, height if micro else 1000)
    room = picture_room(whole, frame, label, sunken=obj.SUNKEN, micro=micro)
    # C-more 9.03 would draw the picture over the line of this frame.
    line = 2 if frame == Frame.SIMPLE and not micro else 0
    return whole.width - room.width + line, whole.height - room.height + line


def _fit(
    file: PictureFile, rect: Rect, obj: _Bitmap, enlarge: bool
) -> tuple[bool, tuple[int, int] | None]:
    """Return whether C-more must stretch *file* in *obj* if it has the rectangle *rect*.

    The second result is the size that pycmore gives the file first, or None. If C-more 9.03 stretches a picture
    in the frame Simple, it draws it over the line of the frame. So pycmore does that itself. C-more Micro
    reduces a picture badly, because it leaves out rows and columns. So pycmore does that too.
    """
    across, down = _around(obj, rect.height)
    # `_Bitmap.frame_problem` reports a frame that leaves no room.
    width, height = max(1, rect.width - across), max(1, rect.height - down)
    scale = min(width / file.width, height / file.height)
    if scale == 1 or (scale > 1 and not enlarge):
        return False, None
    long = scale < 1 and max(file.width, file.height) > _LONGEST
    if long or (scale < 1 if obj.micro else obj.shown_frame() == Frame.SIMPLE):
        return False, drawn_size(file, width, height, stretch=True, keep_ratio=True)
    return True, None


# A screen can have many lamps with the same drawing, and a drawing takes about 50 ms. `write_script` runs the
# call of a picture several times, and a large picture takes seconds.
_remembered = lru_cache(maxsize=80)(PictureFile.on)


def _image(file: PictureFile, obj: _Bitmap, enlarge: bool, back: int) -> Image:
    """Return *file* as *obj* shows it on an area with the color *back*, in its own shape."""
    fit, size = _fit(file, obj.rect, obj, enlarge)
    if not obj.placed:
        size = None  # The object is only checked. To change the size of a file can take seconds.
    found = _remembered(file, _rgb(back), size)
    return Image(
        picture=replace(found, transparent=None),
        stretch=fit or None,
        keep_ratio=fit or None,
        transparent=None if found.transparent is None else True,
        transparent_color=found.transparent,
    )


# The fields that `_Bitmap.as_read` removes if they have no effect.
_WITH_NO_EFFECT = ("alignment", "transparent_color")
# The fields that `picture` sets from its files.
_SHOWN = ("picture", "stretch", "keep_ratio", "transparent", "transparent_color")


def _own(rule: Rule) -> Rule:
    return rule


def _image_rows(ids: Mapping[str, int], held: Any = _own) -> tuple[tuple[str, int, Rule], ...]:
    """Return the rows of an `Image` with the property *ids*. *held* turns a rule into that of the
    property."""
    rules = {
        "picture": _PICTURE,
        "keep_ratio": ON_OFF,
        "stretch": ON_OFF,
        "back_color": _BACK_COLOR,
        "transparent": ON_OFF,
        "transparent_color": _RGB,
    }
    return tuple((name, ids[name], held(rule)) for name, rule in rules.items() if name in ids)


_ARRAYS = {
    "picture": 0xE194,
    "keep_ratio": 0x92D4,
    "stretch": 0x92D5,
    "back_color": 0xB118,
    "transparent": 0x92D9,
}
_ON = dict(zip(_ARRAYS, (0x6192, 0x12C5, 0x12C4, 0x30E0, 0x12C8), strict=True))
_OFF = dict(zip(_ARRAYS, (0x6193, 0x12CC, 0x12CB, 0x30E1, 0x12CF), strict=True))


@dataclass(frozen=True)
class _Bitmap(StyledObject):
    """What the four types have in common. It is not a type of the editor."""

    ROLES: ClassVar[tuple[str, ...]] = ("page",)
    SHAPE: ClassVar[bool] = True
    SUNKEN: ClassVar[bool] = True
    """True if C-more draws the object as a lamp, with a groove inside a thick frame."""
    FROM_FILES: ClassVar[frozenset[str]] = frozenset(
        {*_SHOWN, "pictures", "transparent_colors", "count", "alignment"}
        | {"drawn_width", "drawn_height"}
    )

    _: KW_ONLY
    #: What `picture` got. The project does not hold it. `Source` says how to use it again.
    source: Source | None = field(default=None, compare=False, repr=False)

    def images(self) -> tuple[Image, ...]:
        """Return the `Image` of each state, in the order of `source`."""
        raise NotImplementedError

    def with_images(self, change: Callable[[Image], Image]) -> Self:
        """Return the object with the result of *change* for the `Image` of each state."""
        raise NotImplementedError

    def colors_inside(self) -> set[int]:
        return (
            set()
        )  # Nobody has looked at a small picture with a label in the simulator of the EA9 editor.

    def picture_files(self) -> tuple[PictureFile, ...] | None:
        images = self.images()
        if all(image.picture is None for image in images):
            return ()
        # A file can have an object that is larger than every panel.
        width, height = (min(MAX_SIDE, max(1, side)) for side in self.room(self.rect))
        alignment = getattr(self, "alignment", None)
        return tuple(
            image.file(width, height, alignment, smooth=not self.micro) for image in images
        )

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        if not project.micro:
            return obj, notes
        new = obj._with_flags(Image.from_micro)
        for prop in self.SETTINGS:
            was, now = get_field(obj, prop.path), get_field(new, prop.path)
            if was is None or was == now:
                continue
            if now:
                why = "C-more Micro then stretches the picture too."
                notes = [*notes, (prop.path, was, why)]
            elif was not in (True, _WHITE):
                # A state without a picture has True and white if the file has no settings for it, so nobody
                # chose them.
                notes = [*notes, (prop.path, was, "There is no picture.")]
        unused = {
            path: reason
            for path, reason in new.ignored().items()
            if get_field(new, path) is not None and path.rpartition(".")[2] in _WITH_NO_EFFECT
        }
        for path, reason in unused.items():
            # A file without a transparent color gets white, so nobody chose it.
            if (value := get_field(new, path)) != _WHITE:
                notes = [*notes, (path, value, f"It has no effect, because {reason}")]
        return with_fields(new, dict.fromkeys(unused)), notes

    def fitted(self, project: ProjectContents) -> Self:
        obj = super().fitted(project)
        return obj._with_flags(Image.for_micro) if project.micro else obj

    def _with_flags(self, change: Callable[[Image], Image]) -> Self:
        # A setting of a field is in `extra` if the file has it twice. The field cannot have a value then.
        ids = {prop.id for prop in self.SETTINGS}
        return self if any(item.id in ids for item in self.extra) else self.with_images(change)

    def grown(self, across: Fraction, down: Fraction) -> Self:
        room = Rect(0, 0, *(max(1, side) for side in self.room(self.rect)))
        thin = self.shown_frame() == Frame.SIMPLE

        def change(image: Image) -> Image:
            picture = image.picture
            if picture is None or (image.stretch and not thin):
                return image
            if image.stretch:
                # `_fit` says why C-more must not stretch a picture in this frame.
                options = {"stretch": True, "keep_ratio": bool(image.keep_ratio)}
                size = drawn_size(picture, room.width, room.height, **options)
            else:
                size = tuple(
                    min(MAX_SIDE, max(1, round(side * factor)))
                    for side, factor in ((picture.width, across), (picture.height, down))
                )
            return replace(image, picture=resampled(picture, *size), stretch=None, keep_ratio=None)

        return self.with_images(change)

    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        return self.frame_problem(rect)

    def room(self, rect: Rect) -> tuple[int, int]:
        """Return the width and the height that the frame and the label leave in *rect*. They can be negative."""
        across, down = _around(self, rect.height)
        return rect.width - across, rect.height - down

    def frame_problem(self, rect: Rect, *, text: int = 0) -> str | None:
        """Return why the frame leaves no room for a picture in the size of *rect*, or None.

        *text* is the height of a text of its own that needs a part of *rect* too.
        """
        across, down = _around(self, rect.height)
        side, down = across // 2, down + text
        if rect.width > across and rect.height > down:
            return None
        label = " and the label needs room too" if down > across else ""
        return (
            f"Each side of the frame is {side} {_plural(side, 'pixel')} wide{label}, so there is no room for "
            f"a picture. Make the object larger than {across} x {down} pixels, or remove the "
            "frame."
        )

    def _images(self, theme: Theme, backs: Sequence[int | None]) -> list[Image]:
        """Return each file of `source` as the object shows it. *backs* has their back colors."""
        # `Call.place` measures an object that has no rectangle yet.
        if self.source is None or self.rect is NO_RECT:
            return []
        page = theme.label.back
        # `look` gives the frame None to an object that has none. Without a number, C-more Micro draws its default one.
        framed = self if self.shown_frame() is not None else replace(self, frame=Frame.NONE)
        return [
            _image(file, framed, self.source.enlarge, page if back in (None, NO_COLOR) else back)
            for file, back in zip(self.source.files, backs, strict=True)
        ]


@dataclass(frozen=True)
class _OnePicture(_Bitmap):
    """What the two types with one picture have in common."""

    DRAWN: ClassVar[frozenset[str]] = frozenset({*_SHOWN, "back_color", "alignment", "angle"})
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"drawn_width", "drawn_height"})
    WHITE_IS_CLEAR: ClassVar[bool] = False
    """True if C-more leaves out white in an object with `transparent` and no `transparent_color`."""

    _: KW_ONLY
    picture: Picture | None = None
    back_color: int | None = None
    back_effect: int | None = None
    stretch: bool | None = None
    keep_ratio: bool | None = None
    alignment: Alignment | None = None
    transparent: bool | None = None
    transparent_color: Color | None = None
    angle: int | None = None
    drawn_width: int | None = None
    drawn_height: int | None = None

    def _image(self) -> Image:
        return Image(
            self.picture,
            self.back_color,
            self.stretch,
            self.keep_ratio,
            self.transparent,
            self.transparent_color,
        )

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        found: dict[str, Any] = {"back_color": NO_COLOR}
        for image in self._images(theme, [self.back_color]):
            found |= {name: getattr(image, name) for name in _SHOWN}
        return found

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.picture is None:
            yield "picture is None. Pass a Picture."
            return
        for name, problem in self._image().problems(white=self.WHITE_IS_CLEAR):
            yield f"{name} {problem}"

    def size_warning(self, rect: Rect, *, touch: int) -> str | None:
        """Return why an alignment that the caller of `picture` set has no effect, or None."""
        if self.alignment is None or self.source is None:
            return None
        (file,) = self.source.files
        stretched, _ = _fit(file, rect, self, self.source.enlarge)
        if not stretched:
            return None
        text = (
            "settings['alignment'] has no effect there, because the picture does not have its own "
            "size, and C-more then puts it in the middle. Remove the alignment. Or pass grow=1 and no "
            f"size, in a space of at least {file.width} x {file.height} pixels."
        )
        short = f"{OBJECT} does not have its own size, so settings['alignment'] has no effect"
        advice = ("Remove what has no effect.",)
        return Flaw(text, kind="unused", short=short, advice=advice)

    def ignored(self) -> dict[str, str]:
        reasons = self._image().ignored()
        if self.stretch:
            reasons["alignment"] = (
                "C-more puts a picture that it stretches in the middle. Remove alignment, or set "
                "stretch to False."
            )
        return reasons

    def ignored_problems(self) -> Iterator[str]:
        # An old project can have an alignment without an effect, and `size_warning` reports that of a call.
        obj = replace(self, alignment=None) if self.stretch else self
        yield from super(_OnePicture, obj).ignored_problems()

    def images(self) -> tuple[Image, ...]:
        return (self._image(),)

    def with_images(self, change: Callable[[Image], Image]) -> Self:
        image = change(self._image())
        return replace(self, **{f.name: getattr(image, f.name) for f in fields(image)})

    def fitted(self, project: ProjectContents) -> Self:
        # An object from a file can lack its picture. `problems` refuses that.
        if project.micro or self.picture is None:
            return super().fitted(project)
        width, height = drawn_size(
            self.picture,
            self.rect.width,
            self.rect.height,
            stretch=bool(self.stretch),
            keep_ratio=bool(self.keep_ratio),
        )
        return replace(self, drawn_width=width, drawn_height=height)

    def face(self, state: str) -> Face:
        return self._image().face(micro=self.micro, alignment=self.alignment, angle=self.angle)

    def shown_frame(self) -> int:
        return 0


def _one_picture(color: tuple[int, Rule]) -> tuple[Prop, ...]:
    """Return the rows of a type with one picture. *color* is the property of the transparent one."""
    pictures = _image_rows(_ARRAYS, One)
    return rows(
        ("angle", 0x36B9, Angle(-360, 360)),
        *pictures,
        ("back_effect", 0xB2D8, One(EFFECT)),
        ("alignment", 0xA2D6, One(choice(Alignment))),
        ("transparent_color", *color),
        ("drawn_width", 0x3458, Int(1, 0x7FFF)),
        ("drawn_height", 0x3459, Int(1, 0x7FFF)),
    )


@dataclass(frozen=True)
class StaticBitmap(_OnePicture):
    """A picture that does not change.

    The fields are those of `Image`. `angle` turns the picture clockwise around its middle.
    `write_ea9` sets `drawn_width` and `drawn_height`, the size that the EA9 editor stores for the
    picture. C-more does not use it.

    C-more 9.03 drops the condition in `visibility` on this type, so `write_ea9` refuses it. Use an
    `AnimationBitmap` for that. C-more Micro has no `AnimationBitmap`, and there a `StaticBitmap` can have a
    condition. It cannot have an `angle` there.

    `write_ea9` refuses these:

    - no `picture`
    - an `alignment` with `stretch`, `keep_ratio` without `stretch`, and a `transparent_color` without
      `transparent`, because they have no effect
    - a condition, and TURN or a frame type in `extra`, because C-more drops or ignores them
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *VISIBILITY,
        *_one_picture((0x473C, _RGB)),
        *END,
    )
    WHITE_IS_CLEAR: ClassVar[bool] = True
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {
        0x2452: "TURN",
        0x21FB: "FRAME",
    }
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = {
        0x2452: "C-more does not turn the picture. Use angle.",
        **{prop.id: "C-more draws no frame around this type." for prop in FRAME_TYPE},
    }

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        if self.visibility != Visibility() and not project.micro:
            yield (
                "visibility has a condition. C-more drops the condition of this type, so the picture would always "
                "show. Use an AnimationBitmap."
            )

    def moved_to_cm5(self, project: ProjectContents) -> tuple[Any, list[tuple[str, object, str]]]:
        if not self.visibility.enabled:
            return replace(self, visibility=Visibility()), []
        names = [f.name for f in fields(self) if f.init and f.name != "transparent_color"]
        clear = (self.transparent_color or _WHITE) if self.transparent else None
        same = {name: getattr(self, name) for name in names}
        return AnimationBitmap(**same, transparent_color=clear), []


# The editor names these flags Move Animation, Size Animation and Rotation Animation.
_ANIMATIONS = frozenset({0x15AB, 0x15DD, 0x160F})


@dataclass(frozen=True)
class AnimationBitmap(_OnePicture):
    """A picture that can have a condition in `visibility`.

    The fields are those of `StaticBitmap`. In the editor, the type can also move, turn and show
    several pictures. pycmore has no fields for that.

    `write_ea9` refuses what it refuses for a `StaticBitmap`, except for the settings in `extra`. It
    also refuses `transparent` without a `transparent_color`, and a `count` other than 1.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *VISIBILITY,
        *rows(("count", 0x32DC, Int(0, _MOST_STATES))),
        *_one_picture((0xC2DA, One(_RGB))),
        *END,
    )
    NO_LOOK: ClassVar[frozenset[str | int]] = _OnePicture.NO_LOOK | {"count"}
    MICRO_ADVICE: ClassVar[str] = "Use a StaticBitmap instead."

    _: KW_ONLY
    #: The number of pictures. `write_ea9` sets it to 1.
    count: int | None = None

    @property
    def moves(self) -> bool:
        """Whether a tag moves the picture, turns it or changes its size."""
        return any(item.id in _ANIMATIONS and item.value is True for item in self.extra)

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        if self.count not in (None, 1):
            yield f"count is {self.count}, and there is 1 picture. Remove count."

    def fitted(self, project: ProjectContents) -> Self:
        return replace(super().fitted(project), count=1)


_STATES = (
    *group("on", *_image_rows({**_ON, "transparent_color": 0x473C})),
    *group("off", *_image_rows({**_OFF, "transparent_color": 0x473D})),
)


@dataclass(frozen=True)
class DynamicBitmap(_Bitmap):
    """A picture for each state of a Discrete tag.

    A state whose `Image.picture` is None shows nothing but its back color.

    `write_ea9` refuses these:

    - no tag, or no picture at all
    - a state without a picture that sets another field of `Image` than `back_color`
    - `keep_ratio` without `stretch`, and `transparent` or `transparent_color` without the other
    - a frame that leaves no room for a picture
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(DISCRETE, writes=False),
        *_STATES,
        *VISIBILITY,
        *END,
    )
    DRAWN: ClassVar[frozenset[str]] = frozenset(prop.path for prop in _STATES)

    _: KW_ONLY
    tag: str | None = None
    on: Image = field(default_factory=Image)
    off: Image = field(default_factory=Image)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        found: dict[str, Any] = {
            "frame": 0,
            "on.back_color": NO_COLOR,
            "off.back_color": NO_COLOR,
        }
        images = self._images(theme, [self.on.back_color, self.off.back_color])
        for state, image in zip(("on", "off"), images, strict=False):
            found |= {f"{state}.{name}": getattr(image, name) for name in _SHOWN}
        return found

    def with_pictures(self) -> Self:
        """Return the object with the pictures of its `source`, which have no partly clear pixels."""
        assert self.source is not None
        enlarge = self.source.enlarge
        on, off = (
            replace(_image(file, self, enlarge, _GRAY), back_color=image.back_color)
            for file, image in zip(self.source.files, (self.on, self.off), strict=True)
        )
        return replace(self, on=on, off=off)

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.on.picture is None and self.off.picture is None:
            yield "on.picture and off.picture are None. Pass a Picture for at least one of them."
        if problem := self.frame_problem(self.rect):
            yield f"frame is {shown(self.shown_frame())}. {problem}"
        for state in ("on", "off"):
            for name, problem in getattr(self, state).problems():
                yield f"{state}.{name} {problem}"

    def ignored(self) -> dict[str, str]:
        return {
            f"{state}.{name}": reason
            for state in ("on", "off")
            for name, reason in getattr(self, state).ignored().items()
        }

    def images(self) -> tuple[Image, ...]:
        return self.on, self.off

    def with_images(self, change: Callable[[Image], Image]) -> Self:
        return replace(self, on=change(self.on), off=change(self.off))

    def face(self, state: str) -> Face:
        image, other = (self.on, "off") if state == "on" else (self.off, "on")
        return replace(image.face(micro=self.micro), unused=frozenset({other}), sunken=self.SUNKEN)


@dataclass(frozen=True)
class BitmapButton(DynamicBitmap, _Button):
    """A button that shows a picture for each state of a Discrete tag, and changes a Discrete tag.

    A press changes `tag`. The button shows the picture of `on` while `lamp` is on. Give it the same tag
    in both fields if it shows the tag that it changes.

    `write_ea9` refuses these:

    - a button that has only one of the two tags, because C-more leaves the other one empty and says nothing
    - what it refuses for a `DynamicBitmap` and for a `PushButton`
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("tag", 0x3067, TagRef(DISCRETE, needed=True, writes=True)),  # BUTTONTAGID
            ("lamp", 0x3066, TagRef(DISCRETE, needed=True, writes=False)),  # INDICATORTAGID
        ),
        *ACTION,
        *_STATES,
        *LABEL,
        *PRESS,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = PushButton.ROLES
    SHAPE: ClassVar[bool] = False
    SUNKEN: ClassVar[bool] = False
    COUNTS_FRAME: ClassVar[bool] = True
    NO_LOOK: ClassVar[frozenset[str | int]] = _Button.NO_LOOK | {"lamp"}
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"BITMAP BUTTON"})

    _: KW_ONLY
    lamp: str | None = None

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        plain = theme.colors(role)
        # A button that shows its own tag changes during a press, as the one of `button` does.
        pressed = theme.pressed if self.lamp == self.tag else None
        colors = {"on": (pressed or plain).back, "off": plain.back}
        if self.frame is not None and self.shown_frame() == Frame.NONE:
            colors = dict.fromkeys(colors, NO_COLOR)  # The caller wants the bare picture.
        for state in colors:
            if (own := getattr(self, state).back_color) is not None:
                colors[state] = own
        found: dict[str, Any] = {"frame": theme.frame}
        found |= {f"{state}.back_color": back for state, back in colors.items()}
        # The room for the picture depends on the frame and the label, and the theme can decide both.
        label = replace(self.label, font=self.label.font or theme.label_font)
        # `extra` can have the font too, if a file has it twice. It does not change the room.
        framed = replace(self, label=label, extra=())
        if self.shown_frame() is None:
            framed = replace(framed, frame=theme.frame)
        images = framed._images(theme, list(colors.values()))
        for state, image in zip(colors, images, strict=False):
            found |= {f"{state}.{name}": getattr(image, name) for name in _SHOWN}
        return found

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        yield from _Button.problems(self, project)

    def ignored(self) -> dict[str, str]:
        return {**super().ignored(), **_Button.ignored(self)}

    def standard_width(self, width: int, project: ProjectContents) -> int:
        """Return the width for a picture of *width* pixels, with room for a finger and for the label."""
        label, around = self.shown_label(), _around(self)[0]
        words = text_lines(label.text, label.font).free_width() if label else 0
        return max(width + around, TOUCH + self._beside()[0], words + around)

    def standard_height(self, height: int, project: ProjectContents) -> int:
        return max(height + _around(self)[1], TOUCH + self._beside()[1])

    def _beside(self) -> tuple[int, int]:
        """Return how much of the width and the height an operator cannot press."""
        side = 1000
        box = self.pressed_box(Rect(0, 0, side, side))
        return side - box.width, side - box.height


@dataclass(frozen=True)
class MultiStateBitmap(_Bitmap):
    """A picture for each value of a tag that holds a whole number.

    `values` has the values from low to high, and `pictures` the picture of each. The other tuples
    have an entry for each picture too, and mean the same as the fields of `Image`.

    `write_ea9` refuses these:

    - values that do not go up, because C-more 9.03 enlarged a picture of such an object in a test
    - a value that the tag cannot hold
    - a tuple that does not have an entry for each picture. Only `transparent` and `transparent_colors`
      can be None.
    - a `count` other than the number of pictures
    - no tag, or no pictures
    - `keep_ratio` without `stretch`, and `transparent` without a transparent color
    - a frame that leaves no room for a picture

    A value cannot be negative, because nobody knows how C-more reads it.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(_INTEGER, writes=False),
        *rows(
            ("count", 0x32DC, Int(0, _MOST_STATES)),
            ("values", 0xC2D1, Each(Int(0, 2**31 - 1), _MOST_STATES, gaps=False)),
            ("pictures", 0xE194, Each(_PICTURE, _MOST_STATES, gaps=False)),
            ("keep_ratio", 0x92D4, Each(ON_OFF, _MOST_STATES, gaps=False)),
            ("stretch", 0x92D5, Each(ON_OFF, _MOST_STATES, gaps=False)),
            ("back_colors", 0xB118, Each(_BACK_COLOR, _MOST_STATES, gaps=False)),
            ("transparent", 0x92D9, Each(ON_OFF, _MOST_STATES, gaps=False)),
            ("transparent_colors", 0xC2DA, Each(_RGB, _MOST_STATES, gaps=False)),
            ("other_value", 0x26A1, choice(OtherValue)),
        ),
        *VISIBILITY,
        *END,
    )
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"pictures", "keep_ratio", "stretch", "back_colors", "transparent", "transparent_colors"}
    )
    BCD_STATES: ClassVar[tuple[str, str, str] | None] = ("values", "other_value", "picture")
    # The preview shows the first state, and says nothing about the other values of the tag.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"count", "values", "other_value"})
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {
        _NUMBER_TYPE: "NUMBERTYPE",
        0xA2D6: "BMPALIGNMENTARRAY",
    }
    # The editor names this Image Number. It means that `values` are values of the tag.
    MICRO_FIXED: ClassVar[tuple[Property, ...]] = (Property(_NUMBER_TYPE, 1),)

    _: KW_ONLY
    tag: str | None = None
    #: The number of pictures. `write_ea9` sets it.
    count: int | None = None
    values: tuple[int, ...] | None = None
    pictures: tuple[Picture, ...] | None = None
    keep_ratio: tuple[bool, ...] | None = None
    stretch: tuple[bool, ...] | None = None
    back_colors: tuple[int, ...] | None = None
    transparent: tuple[bool, ...] | None = None
    transparent_colors: tuple[Color, ...] | None = None
    other_value: OtherValue | None = None

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        found: dict[str, Any] = {"frame": 0, "other_value": OtherValue.NOTHING}
        count = len(self.source.files) if self.source else len(self.pictures or ())
        if count:
            found["back_colors"] = (NO_COLOR,) * count
        backs = self.back_colors or (None,) * count
        if images := self._images(theme, backs if len(backs) == count else (None,) * count):
            # Each state gets an entry, because nobody knows what C-more does with a missing one.
            found |= {
                "pictures": tuple(image.picture for image in images),
                "keep_ratio": tuple(bool(image.keep_ratio) for image in images),
                "stretch": tuple(bool(image.stretch) for image in images),
                "transparent": tuple(bool(image.transparent) for image in images),
                "transparent_colors": tuple(image.transparent_color or _WHITE for image in images),
            }
        return found

    def images(self) -> tuple[Image, ...]:
        return tuple(self._image(n) for n in range(len(self.pictures or ())))

    def with_images(self, change: Callable[[Image], Image]) -> Self:
        if self.pictures is None:
            return self
        images = [change(image) for image in self.images()]
        return replace(
            self,
            pictures=tuple(image.picture for image in images),
            keep_ratio=tuple(bool(image.keep_ratio) for image in images),
            stretch=tuple(bool(image.stretch) for image in images),
            transparent=tuple(bool(image.transparent) for image in images),
            transparent_colors=tuple(image.transparent_color or _WHITE for image in images),
        )

    def _image(self, n: int) -> Image:
        """Return the picture of the state *n*. Each entry can be missing."""

        def entry(values: Sequence[Any] | None) -> Any:
            return values[n] if values is not None and n < len(values) else None

        return Image(
            entry(self.pictures),
            entry(self.back_colors),
            entry(self.stretch),
            entry(self.keep_ratio),
            entry(self.transparent),
            entry(self.transparent_colors),
        )

    def problems(self, project: ProjectContents) -> Iterator[str]:
        values = self.values or ()
        tag = self.known_tag(project, "tag")
        if tag is not None and tag.data_type in _INTEGER.types:
            _, high = WHOLE_NUMBERS[tag.data_type]
            if values and max(values) > high:
                yield (
                    f"values has {max(values)}. The tag {self.tag!r} is of the type "
                    f"{tag.data_type}, which holds at most {high}. Remove the value, or use "
                    "another tag."
                )
        if self.pictures is None:
            yield "pictures is None. Pass a Picture for each value."
            return
        count, uneven = len(self.pictures), False
        if project.micro and count > _MOST_MICRO_STATES:
            yield (
                f"pictures has {count} entries. C-more Micro shows at most {_MOST_MICRO_STATES} pictures in one "
                "object. Use a second object for the others."
            )
        for name in ("values", "keep_ratio", "stretch", "back_colors"):
            uneven |= (found := len(getattr(self, name) or ())) != count
            if found != count:
                yield f"{name} has {found} entries, and there are {count} pictures. {_ENTRIES}"
        for name in ("transparent", "transparent_colors"):
            entries = getattr(self, name)
            if entries is not None and len(entries) != count:
                uneven = True
                yield (
                    f"{name} has {len(entries)} entries, and there are {count} pictures. {_ENTRIES}"
                )
        if self.count not in (None, count):
            yield f"count is {self.count}, and there are {count} pictures. Remove count."
        if problem := self.frame_problem(self.rect):
            yield f"frame is {shown(self.shown_frame())}. {problem}"
        if uneven:
            return
        if list(values) != sorted(set(values)):
            yield (
                f"values is {cut(shown(values), 60)}. Sort the values from low to high, with each one time, "
                "and the pictures with them."
            )
        for n in range(count):
            for name, problem in self._image(n).problems():
                yield f"{name}[{n}] {problem}"

    def ignored(self) -> dict[str, str]:
        # `look` gives each state an entry in both tuples, also if no state has a transparent color.
        if self.transparent is not None:
            return {}
        return {"transparent_colors": "transparent is None. Set transparent too, or remove them."}

    def fitted(self, project: ProjectContents) -> Self:
        return replace(super().fitted(project), count=len(self.pictures or ()))

    def guess(self) -> str | None:
        value = self.seen.get(self.tag)
        if value in (None, *(self.values or ())) or self.other_value == OtherValue.NOTHING:
            return None
        return f"There is no picture for {value}, and the preview does not show what C-more shows then."

    def face(self, state: str) -> Face:
        value, values = self.seen.get(self.tag), (None, *(self.values or ()))
        n = values.index(value) if value in values else -1
        image = Image(back_color=NO_COLOR) if n < 0 else self._image(max(0, n - 1))
        return replace(image.face(micro=self.micro), sunken=self.SUNKEN)


_ENTRIES = "Pass one entry for each picture."


def _read(call: Call, argument: str, path: object) -> PictureFile | None:
    """Return the picture in the file at *path*, or report why there is none."""
    if not isinstance(path, str | Path) or "\0" in str(path):
        call.wrong(argument, path, _PATH)
        return None
    if (held := (held_files.get() or {}).get(str(path))) is not None:
        return held
    file = Path(path)
    # `Call.wrong` cuts a long value, so each reason has the full path.
    full = repr(str(file.absolute()))
    try:
        if file.is_dir():
            call.wrong(argument, str(path), f"{full} is a folder. {_PATH}")
            return None
        return decode_file(file.read_bytes())
    except FileNotFoundError:
        call.wrong(argument, str(path), f"There is no file {full}. {_PATH}")
    except OSError as error:
        reason = error.strerror or type(error).__name__
        call.wrong(argument, str(path), f"The file {full} cannot be read: {reason}. {_PATH}")
    except ValueError as error:
        call.wrong(argument, str(path), f"pycmore cannot use the file {full}. {error}")
    return None


def _files(call: Call, paths: Mapping[str, object]) -> list[PictureFile] | None:
    """Return the pictures in the files *paths*, by their arguments, or report a problem."""
    files = [_read(call, argument, path) for argument, path in paths.items()]
    found = [file for file in files if file is not None]
    return found if len(found) == len(files) else None


def _state_files(call: Call, states: object) -> list[PictureFile] | None:
    """Set the values of ``states=`` and return their pictures, or report a problem."""
    states = plain_keys(states)
    if not isinstance(states, Mapping) or not states:
        reason = 'Pass a mapping from each value to a file, as {0: "off.png", 1: "on.png"}.'
        call.wrong("states", states, reason)
        return None
    if wrong := [key for key in states if type(key) is not int or not 0 <= key < 2**31]:
        reason = f"It has the value {cut(shown(wrong[0]), 60)}. Pass whole numbers from 0 to {2**31 - 1}."
        call.wrong("states", states, reason)
        return None
    if len(states) > _MOST_STATES:
        reason = f"It has {len(states)} values. The most is {_MOST_STATES}."
        call.wrong("states", states, reason)
        return None
    values = sorted(states)
    call.set("states", states, {"values": tuple(values)})
    backs = call.setting("back_colors")
    if isinstance(backs, tuple) and len(backs) != len(values):
        call.wrong(
            "settings['back_colors']",
            backs,
            f"It has {len(backs)} {_plural(len(backs), 'color')}, and states= has {len(values)} "
            f"{_plural(len(values), 'value')}. Pass a color for each "
            "value, from the lowest value to the highest.",
        )
    return _files(call, {f"states[{value}]": states[value] for value in values})


def _decide(call: Call) -> None:
    """Keep `settings=` from setting the fields that the files and the size of a call decide."""
    parts = {"on.": "on", "off.": "off"} if issubclass(call.cls, DynamicBitmap) else {"": "file"}
    if call.cls is MultiStateBitmap:
        parts = {"": "states"}
    for prefix, argument in parts.items():
        names = ("picture", "pictures", "transparent", "transparent_color", "transparent_colors")
        call.decide(argument, *(f"{prefix}{name}" for name in (*names, "count")))
        sizes = ("stretch", "keep_ratio", "drawn_width", "drawn_height")
        call.decide("width", *(f"{prefix}{name}" for name in sizes))


def _size(files: Sequence[PictureFile], common: Common[Any]) -> tuple[int, int]:
    """Return the size that all *files* fit in, with the width or the height that the call names."""
    width, height = (
        side if type(side) is int and side > 0 else None
        for side in (common.get("width"), common.get("height"))
    )
    scales = [
        width / file.width if width else height / file.height if height else 1 for file in files
    ]
    sizes = [
        (max(1, round(file.width * scale)), max(1, round(file.height * scale)))
        for file, scale in zip(files, scales, strict=True)
    ]
    return max(size[0] for size in sizes), max(size[1] for size in sizes)


@adds(
    StaticBitmap,
    AnimationBitmap,
    DynamicBitmap,
    MultiStateBitmap,
    size=(1, 1),
    prefix="PI",
    forms=(("file",), ("tag", "on", "off"), ("tag", "states")),
)
def picture(
    file: str | Path | None = None,
    *,
    tag: object = None,
    on: str | Path | None = None,
    off: str | Path | None = None,
    states: Mapping[int, str | Path] | None = None,
    **common: Unpack[Common[PictureSettings]],
) -> None:
    """Add a picture from a PNG or BMP file.

    Pass one of these:

    - *file*, for a picture that does not change: ``picture("logo.png")``. To show it only while a
      bit is on, add ``visible="Fault"``.
    - *tag*, *on* and *off*, for a Discrete tag: ``picture(tag="Run", on="run.png", off="stop.png")``.
    - *tag* and *states*, for a tag that holds a whole number. *states* has the file of each value:
      ``states={0: "empty.png", 1: "half.png", 2: "full.png"}``. While the tag has another value, the
      object shows nothing.

    The picture keeps its shape. Its standard size is its own size in pixels. With ``width=`` or
    ``height=`` alone, the other side follows from the shape. In a space with another shape, the
    picture is in the middle. ``grow=1`` makes it smaller if there is less space, but never larger
    than its own size. Use it, or a size, for a picture that is too large for the screen. ``width=``,
    ``height=`` and ``at=`` can also make a picture larger, and then it looks less sharp.

    Clear parts of a PNG show the area below. A partly clear pixel is mixed with the color of that
    area: the page, a group or a box.

    With ``at=``, a picture may lie behind the objects that follow it, as a `box` may. But pycmore does
    not know the colors of a picture that lies below another object. A partly clear pixel, and the
    background of a text, then get the color of the page, group or box below both. If you put a picture
    on another picture, use one with hard edges.

    You get a warning if a picture with *tag* covers half or more of another picture with *tag*, and both
    can show at the same time. If both must stay there, set ``on_top=True`` on the upper one.

    On a C-more Micro, *states* can have at most 17 files, and a picture cannot be turned.
    """
    call = Call("picture", Path(file).stem if isinstance(file, str | Path) else None, common)
    files: list[PictureFile] | None = None
    form = call.form(file=file, tag=tag, on=on, off=off, states=states)
    if form == ("file",):
        files = _files(call, {"file": file})
        if common.get("visible") is not None and not _blocks.is_micro():
            call.cls = AnimationBitmap
    elif form == ("tag", "on", "off"):
        call.cls = DynamicBitmap
        call.tag(tag)
        files = _files(call, {"on": on, "off": off})
    elif form == ("tag", "states"):
        call.cls = MultiStateBitmap
        call.tag(tag)
        files = _state_files(call, states)
    _decide(call)
    size = (1, 1)
    if files:
        size = _size(files, common)
        named = any(common.get(side) is not None for side in ("width", "height", "at"))
        call.default("source", Source(tuple(files), enlarge=named))
    angle = call.setting("angle")
    # The layout checks only the rectangle. A picture that is upside down stays inside it.
    if type(angle) is int and angle % 180:
        call.wrong(
            "settings['angle']",
            angle,
            "The turned picture could leave its rectangle and cover other objects. Pass 180, or "
            "turn the picture in its file.",
        )
    call.place("page", size=size)


@adds(BitmapButton, size=(TOUCH, TOUCH), prefix="BB", forms=(("file",), ("on", "off")))
def picture_button(
    file: str | Path | None = None,
    *,
    tag: object,
    lamp: object = None,
    on: str | Path | None = None,
    off: str | Path | None = None,
    role: str = "secondary",
    action: ActionName = "momentary_on",
    label: str | None = None,
    press_delay: float | None = None,
    **common: Unpack[Common[PictureButtonSettings]],
) -> None:
    """Add a push button that shows a picture from a PNG or BMP file, and changes a discrete tag.

    Pass one of these:

    - *file*, for a button that always shows the same picture: ``picture_button("gear.png", tag="Setup")``.
    - *on* and *off*, for a picture for each state of the bit:
      ``picture_button(tag="Light", on="lit.png", off="dark.png", action="toggle")``.

    The button shows the bit of *tag*. If the PLC decides whether a press has an effect, pass *lamp* too.
    *tag* is then the command, such as ``"Pump1_Start"``, and the button shows the bit *lamp*, such as
    ``"Pump1_Run"``. Pass *on* and *off* then, because only the pictures show the state of *lamp*.

    By default, *tag* is on while the operator presses the button, as for `button`. `ActionName` has every
    action. *label* is a text above the button. Say there what the button does if the picture does not.

    The button has the frame of a `button`. *role* is a role of a `button`, and sets the
    color behind the picture. With *lamp*, the button has that color in both states.
    Pass ``role="stop"`` for a Stop, so that pycmore can warn if something covers it.

    The button is as large as the picture and its frame, and at least 60 x 60 pixels, so that a finger can
    press it. `picture` describes the files and the sizes. For a picture without a frame and a back color, pass
    ``settings={"frame": "none"}``.
    """
    name = Path(file).stem if isinstance(file, str | Path) else label
    call = Call("picture_button", name, common, label=label, press_delay=press_delay)
    form = call.form(file=file, on=on, off=off)
    paths: dict[str, object] = {"file": file} if form == ("file",) else {"on": on, "off": off}
    files = _files(call, paths) if form else None
    _set_action(call, action)
    held = call.tag(tag)
    if lamp is not None:
        _set_lamp(call, lamp, held)
    elif held is not None:
        call.set("tag", tag, {"lamp": held}, instead="lamp")
    _decide(call)
    size = (TOUCH, TOUCH)
    if files:
        size = _size(files, common)
        named = any(common.get(side) is not None for side in ("width", "height", "at"))
        both = files if len(files) == 2 else files * 2
        call.default("source", Source(tuple(both), enlarge=named))
    call.place(role, size=size)
