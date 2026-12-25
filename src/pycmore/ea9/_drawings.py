"""The drawings of the lamps of C-more Micro, from the program that the user installed.

pycmore itself has none of these drawings. It reads them from the program folder and changes nothing there.
``GraphicIndicatorLight.ini`` in that folder has the files of each style: one for on and one for off, in one or
several sizes. `Drawing` has the word for each style.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import replace
from enum import IntEnum
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING

from ..live._editors import MICRO
from ..live._programs import ProgramError, program_folder
from ._images import Picture, PictureFile, decode_file, enlarged
from ._object import StyledObject

if TYPE_CHECKING:
    from .objects import Screen


class Drawing(IntEnum):
    """What a lamp of C-more Micro shows, with the number of the style in its file."""

    POWER = 0
    POWER_DARK = 1
    PILOT = 2
    INDICATOR = 3
    LED = 4
    LOCK = 5
    CONTACT = 6
    FACE = 7
    SUN = 8
    CHICKEN = 9
    BLUE_LAMP = 100
    GREEN_LAMP = 101
    RED_LAMP = 102
    WHITE_LAMP = 103
    YELLOW_LAMP = 104
    BLUE_DOME = 105
    GREEN_DOME = 106
    RED_DOME = 107
    WHITE_DOME = 108
    YELLOW_DOME = 109
    BLUE_SQUARE = 110
    GREEN_SQUARE = 111
    RED_SQUARE = 112
    WHITE_SQUARE = 113
    YELLOW_SQUARE = 114
    BLUE_FRAMED_SQUARE = 115
    GREEN_FRAMED_SQUARE = 116
    RED_FRAMED_SQUARE = 117
    WHITE_FRAMED_SQUARE = 118
    YELLOW_FRAMED_SQUARE = 119
    BLUE_LED = 120
    GREEN_LED = 121
    RED_LED = 122
    WHITE_LED = 123
    YELLOW_LED = 124
    BLUE_SHINY_LED = 125
    GREEN_SHINY_LED = 126
    RED_SHINY_LED = 127
    WHITE_SHINY_LED = 128
    YELLOW_SHINY_LED = 129


FIRST_IN_COLOR = 100
"""The first style with colors. The drawings below it are black on white."""
_SMALLEST = {0: 19, 1: 19, 2: 19, 3: 11, 4: 11, 5: 16, 6: 10, 7: 11, 8: 13, 9: 22}
_MAGENTA = (255, 0, 255)  # A style with colors has it where the screen shows through.
_WHITE = (255, 255, 255)
# C-more scales a drawing only if the space differs by this many pixels, and no other size is this near.
_SCALED_FROM, _NEAR = 8, 20
# The largest files with colors have this size. The black ones are small, so `lamp_pictures` enlarges them to it.
_LARGE = 240


def micro_folder(script: str = "") -> Path:
    """Return the program folder of C-more Micro. *script* is that of `program_folder`.

    pycmore remembers the answer until `look_again`.

    Raises:
        ProgramError: pycmore found no folder with the program. The code is "settings" if `pycmore.toml` is wrong.
    """
    found = _look(script)
    if isinstance(found, Path):
        return found
    raise ProgramError(*found)


@lru_cache(maxsize=8)
def _look(script: str) -> Path | tuple[str, str]:
    """Return the program folder, or the code and the message of the `ProgramError`."""
    # Only Windows can read a file version. On another system, trust the folder that `pycmore.toml` sets.
    trust = None if sys.platform == "win32" else lambda exe: MICRO.version
    try:
        return program_folder(MICRO.key, script=script, file_version=trust)
    except ProgramError as error:
        return error.code, str(error)


def look_again() -> None:
    """Let the next `micro_folder` look for the program again.

    `panel`, `to_svg`, `move_screens` and `write_script` call this first, because the user can change
    `pycmore.toml` or install the program while Python runs. To look takes about 10 ms, which is too long to do
    it for each lamp.
    """
    _look.cache_clear()


def wrong_setting(script: str = "") -> str | None:
    """Return what is wrong with the program folders in `pycmore.toml`, or None."""
    try:
        micro_folder(script)
    except ProgramError as error:
        return str(error) if error.code == "settings" else None
    return None


def check_settings(screens: Iterable[Screen]) -> None:
    """Call `look_again`, and check `pycmore.toml` if an object of *screens* needs files of C-more Micro.

    Raises:
        ValueError: `pycmore.toml` is wrong.
    """
    look_again()
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, StyledObject) and (problem := obj.setting_problem()):
                raise ValueError(problem)


def smallest(style: Drawing) -> int:
    """Return the size of the smallest drawing of *style*. C-more scales the squares to any size."""
    if style in range(Drawing.BLUE_SQUARE, Drawing.BLUE_LED):
        return 1
    return _SMALLEST.get(style, 30)


def chosen_size(sizes: Iterable[int], side: int) -> tuple[int, bool]:
    """Return which of *sizes* C-more Micro uses in a space, and whether it scales the drawing to the space.

    *side* is the shorter side of the space. The rule comes from pictures of the simulator of an EA3-T4CL with
    spaces of 5 to 250 pixels. A size of 0 stands for a drawing that always fills the space.
    """
    ordered = sorted(sizes)
    size = max((each for each in ordered if each <= side), default=ordered[0])
    larger = next((each for each in ordered if each > size), None)
    alone = larger is None or larger - size >= _NEAR or size > side
    return size, size == 0 or (alone and abs(side - size) >= _SCALED_FROM)


def drawing_files(style: Drawing, script: str = "") -> dict[int, tuple[Path, Path]]:
    """Return the files of *style* for on and for off, by size, or nothing if pycmore does not find C-more Micro.

    *script* is that of `micro_folder`.

    Raises:
        ProgramError: `pycmore.toml` is wrong.
    """
    try:
        folder = micro_folder(script) / "GraphicIndicatorLight"
    except ProgramError as error:
        if error.code == "settings":
            raise
        return {}
    try:
        text = (folder / "GraphicIndicatorLight.ini").read_text("cp1252", errors="replace")
    except OSError:
        return {}
    images = folder / "Image"
    return {
        size: (images / on, images / off)
        for size, (on, off) in _styles(text).get(style, {}).items()
    }


@lru_cache(maxsize=4)
def _styles(text: str) -> Mapping[int, Mapping[int, tuple[str, str]]]:
    """Return the names of the files in *text*, the content of the ``.ini`` file, by style and by size."""
    found: dict[int, dict[int, tuple[str, str]]] = {}
    sizes: dict[int, tuple[str, str]] = {}
    for line in text.splitlines():
        if section := re.fullmatch(r"\s*\[(\d+)\]\s*", line):
            sizes = found.setdefault(int(section[1]), {})
        elif files := re.fullmatch(r"\s*(\d+)\s*=\s*([^,]+?)\s*,\s*([^,]+?)\s*", line):
            # Only the name counts, so that no line can lead out of the folder.
            on, off = (PureWindowsPath(files[n]).name for n in (2, 3))
            sizes[int(files[1])] = on, off
    return found


def drawing_file(path: Path) -> PictureFile | None:
    """Return the drawing in the file at *path*, or None if pycmore cannot read it."""
    try:
        return decode_file(path.read_bytes())
    except (OSError, ValueError):
        return None


def lamp_pictures(style: Drawing, script: str = "") -> tuple[PictureFile, PictureFile] | None:
    """Return the largest drawings of *style* for on and for off, for a panel that is not a C-more Micro.

    A drawing with colors is clear where its file is magenta. Return None if pycmore does not find C-more Micro, or
    cannot read a file. *script* and the exception are those of `drawing_files`.
    """
    if not (files := drawing_files(style, script)):
        return None
    try:
        return _decoded(*files[max(files)], style)
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=len(Drawing))
def _decoded(on: Path, off: Path, style: Drawing) -> tuple[PictureFile, PictureFile]:
    """Return the drawings of *style* in the files *on* and *off*, as `lamp_pictures` does."""
    changed = _large if style < FIRST_IN_COLOR else _clear
    return changed(decode_file(on.read_bytes())), changed(decode_file(off.read_bytes()))


def why_missing(style: Drawing, script: str = "") -> str | None:
    """Return why `lamp_pictures` has no drawings of *style*, and what to do, or None if it has them."""
    try:
        folder = micro_folder(script)
    except ProgramError as error:
        if error.code == "settings":
            return str(error)
        return f"pycmore takes this drawing from the installed C-more Micro. {error}"
    if lamp_pictures(style, script) is None:
        return f"pycmore cannot read the files of this drawing in {folder}. Install C-more Micro again."
    return None


def _large(file: PictureFile) -> PictureFile:
    """Return *file* with each pixel as a square of pixels, so that C-more reduces it and it stays sharp."""
    return enlarged(file, -(-_LARGE // max(file.width, file.height)))


def _clear(file: PictureFile) -> PictureFile:
    pixels = zip(*(file.pixels[part::3] for part in range(3)), strict=True)
    return replace(file, alpha=bytes(0 if pixel == _MAGENTA else 255 for pixel in pixels))


def installed_drawing(
    style: Drawing, side: int, *, on: bool, script: str = ""
) -> tuple[Picture, bool] | None:
    """Return the drawing of *style* for a space whose shorter side is *side*, and whether C-more scales it.

    Return None if pycmore does not find C-more Micro, or cannot read the file. *script* and the exception are
    those of `drawing_files`.
    """
    if not (files := drawing_files(style, script)):
        return None
    size, scaled = chosen_size(files, side)
    if (file := drawing_file(files[size][not on])) is None:
        return None
    picture = file.on(_WHITE)
    clear = _MAGENTA if style >= FIRST_IN_COLOR else None
    return replace(picture, transparent=clear), scaled
