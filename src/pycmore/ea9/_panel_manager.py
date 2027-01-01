"""Read the settings of the Panel Manager in a project of the EA9 editor or of C-more Micro.

They are in the section that starts with ``EA-ATR``. `EA9_SETTINGS` and `MICRO_SETTINGS` have each one that pycmore
knows, with its place and the value of a new project. Add a row there to read another one, but only if its place is
proven. `docs/research/panel-manager-settings.md` has the proof of each row, and the settings that have none.

`found_settings` names what differs from a new project. `without_settings` returns the section as a new project has it,
so a byte that no row explains still counts as one that pycmore does not decode.

Disable Exponent Notation is not here. It is `PanelSize.exponents`, and `project.py` reads it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import NamedTuple

from ._records import _Cursor, _encode_text
from ._schema import LAST_SCREEN

Value = bool | int | str
START_SCREEN = "Start Screen Number"


class Found(NamedTuple):
    """A setting of a project that differs from a new project, by its name in the Panel Manager."""

    name: str
    value: Value
    standard: Value


@dataclass(frozen=True)
class _Setting(ABC):
    """A setting with its *name* in the Panel Manager and its *standard*, the value of a new project."""

    name: str
    standard: Value

    @abstractmethod
    def read(self, section: bytes) -> Value | None:
        """Return the value in *section*, or None if pycmore does not know what the bytes there mean."""

    @abstractmethod
    def reset(self, section: bytes) -> bytes:
        """Return *section* with the bytes that a new project has for the setting."""


@dataclass(frozen=True)
class _Number(_Setting):
    """A number at the byte *at*.

    *blank* is the number of a new project. *values* returns what a number means, or None. Only the bits of *mask*
    belong to the setting.
    """

    at: int
    blank: int
    values: Callable[[int], Value | None]
    mask: int = 0xFF
    size: int = 1

    def read(self, section: bytes) -> Value | None:
        return self.values(self._raw(section) & self.mask)

    def reset(self, section: bytes) -> bytes:
        new = (self._raw(section) & ~self.mask | self.blank).to_bytes(self.size, "little")
        return section[: self.at] + new + section[self.at + self.size :]

    def _raw(self, section: bytes) -> int:
        return int.from_bytes(section[self.at : self.at + self.size], "little")


def _box(name: str, at: int, bit: int, *, standard: bool) -> _Number:
    """Return a check box that is checked if the *bit* is set."""
    return _Number(name, standard, at, bit if standard else 0, bool, bit)


def _up_to(last: int) -> Callable[[int], int | None]:
    """Return a function that returns a number from 1 to *last*, and None for one that the dialog does not accept."""
    return lambda number: number if 1 <= number <= last else None


@dataclass(frozen=True)
class _Frame(_Setting):
    """The frame of the objects that have the frame ``default``. The name of its style is a text at the byte *at*.

    *styles* has the bytes that follow the name of each style.
    """

    at: int
    styles: Mapping[str, bytes]

    def read(self, section: bytes) -> Value | None:
        name, end = self._name(section)
        after = self.styles.get(name)
        return None if after is None or not section.startswith(after, end) else name

    def reset(self, section: bytes) -> bytes:
        name, end = self._name(section)
        new = _encode_text(str(self.standard)) + self.styles[str(self.standard)]
        return section[: self.at] + new + section[end + len(self.styles[name]) :]

    def _name(self, section: bytes) -> tuple[str, int]:
        """Return the name, or "" if there is no text, and the byte after it."""
        cursor = _Cursor(section, self.at)
        try:
            return cursor.text(), cursor.pos
        except ValueError:
            return "", self.at


@dataclass(frozen=True)
class _BannerSize(_Setting):
    """The size of the text in the alarm banner. Each of the nine languages has it, next to its font.

    *sizes* are those that the dialog offers.
    """

    sizes: tuple[int, ...]

    def read(self, section: bytes) -> Value | None:
        found = {section[at : at + 2] for at in self._places(section)}
        # The dialog has one size for all languages.
        size = int.from_bytes(found.pop(), "little") if len(found) == 1 else None
        return size if size in self.sizes else None

    def reset(self, section: bytes) -> bytes:
        new = bytearray(section)
        for at in self._places(section):
            new[at : at + 2] = int(self.standard).to_bytes(2, "little")
        return bytes(new)

    @staticmethod
    def _places(section: bytes) -> list[int]:
        """Return where the size of each language is, or an empty list.

        Before the languages come the password groups, which pycmore does not read. So it looks for nine entries in a
        row that end `_AFTER_LANGUAGES` bytes before the end of the section. It starts at the end, because the bytes
        before the second entry can look like a first one.
        """
        for start in range(len(section) - _AFTER_LANGUAGES, _FRAME_AT, -1):
            cursor, places = _Cursor(section, start), []
            try:
                for _ in range(9):
                    language = cursor.text()
                    cursor.take(1)
                    font = cursor.text()
                    if not (language and font):
                        raise cursor.error("a language has a name and a font.")
                    cursor.take(2)  # The size of another banner.
                    places.append(cursor.pos)
                    cursor.take(2)
            except ValueError:
                continue
            if cursor.pos == len(section) - _AFTER_LANGUAGES:
                return places
        return []


_FRAME_AT = 76  # Where an `.eap9` file has the name of the frame style.
_AFTER_LANGUAGES = 13  # The bytes after the nine languages in an `.eap9` file.
# The names of the styles, from frame.ini in the program folder of the EA9 editor.
EA9_STYLES = tuple(
    "Default 3D1 3D2 3D3 3D4 3D5 3D6 Simple Aqua Black Classic Classic2 Gray1 Gray2 Gray3 Gray4 Gray5 Green".split()
)


def _pictures(edge: int, entry: str, inner_edge: int, display: str) -> bytes:
    """Return the two pictures of a style of C-more Micro, each with the width of its edge."""
    return b"".join(
        _encode_text(f"{picture}.bmp") + width.to_bytes(2, "little")
        for width, picture in ((edge, entry), (inner_edge, display))
    )


# From EA_.ini in the program folder of C-more Micro.
_MICRO_STYLES = {
    "Classic1": _pictures(3, "Frame_W_Classic2p", 5, "Frame_R_Classic2p"),
    "Classic2": _pictures(2, "Frame_W_Classic2p", 2, "Frame_R_Classic3p"),
    "Black": _pictures(4, "Frame_W_Black2p", 4, "Frame_R_Inner"),
    "Aqua": _pictures(4, "FrameButton", 8, "FrameReadOnly"),
    "NewBlack": _pictures(4, "Frame_W_Black2", 8, "Frame_R_Inner"),
    "NewClassic": _pictures(4, "Frame_W_Classic1", 9, "Frame_R_Classic1"),
    "NewClassic2": _pictures(3, "Frame_W_Classic2", 7, "Frame_R_Classic2"),
    "Gray1": _pictures(3, "Frame_W_Gray1", 6, "Frame_R_Inner"),
    "Gray2": _pictures(2, "Frame_W_Gray1", 6, "Frame_R_Inner"),
    "Gray3": _pictures(4, "Frame_W_Gray3", 7, "Frame_R_Inner"),
    "Gray4": _pictures(4, "Frame_W_Gray4", 7, "Frame_R_Inner"),
    "Gray5": _pictures(4, "Frame_W_Gray5", 7, "Frame_R_Inner"),
    "Green": _pictures(4, "Frame_W_Green1", 7, "Frame_R_Inner"),
}

EA9_SETTINGS: tuple[_Setting, ...] = (
    _Number(START_SCREEN, 1, 60, 1, _up_to(LAST_SCREEN), 0xFFFF, 2),
    _Number("Alarm Display Time (sec)", 5, 62, 5, _up_to(60)),
    _Number("Default Language Number", 1, 66, 0, lambda n: n + 1 if n < 9 else None),
    _box("Display Large Key Pad On Panel", 67, 0x04, standard=False),
    _Frame("Default Frame Style", "3D5", _FRAME_AT, dict.fromkeys(EA9_STYLES, b"")),
    _BannerSize("Alarm Banner Text Size", 9, (9, 14, 18)),
)
MICRO_SETTINGS: tuple[_Setting, ...] = (
    _Number(START_SCREEN, 1, 60, 1, _up_to(LAST_SCREEN), 0xFFFF, 2),
    # EA1-PGM shows the box as checked if the upper half of the byte is 2.
    _Number(
        "Numeric Entry and Text Entry Clear Option",
        False,
        68,
        0x10,
        {0x10: False, 0x20: True}.get,
        0xF0,
    ),
    # EA1-PGM shows the box as checked for 0 and for 1.
    _Number("Enable Text Antialiasing", True, 74, 0, {0: True, 1: True, 2: False}.get),
    _box("Touch Screen / Function Key Beep", 67, 0x01, standard=True),
    _Frame("Frame Style", "Classic2", 75, _MICRO_STYLES),
)

EA9_NAMES = {
    START_SCREEN: START_SCREEN,
    "Touch Screen / Function Key Beep": "Enable Beep",
    "Frame Style": "Default Frame Style",
}
"""The name in the EA9 editor and in C-more 9.03 of each setting of `MICRO_SETTINGS` that they have too."""


def found_settings(section: bytes | None, *, micro: bool) -> list[Found]:
    """Return the settings in *section* that differ from a new project. With *micro*, it is that of a C-more Micro."""
    section = section or b""
    values = ((each, each.read(section)) for each in _settings(section, micro))
    return [
        Found(each.name, value, each.standard)
        for each, value in values
        if value is not None and value != each.standard
    ]


def without_settings(section: bytes, *, micro: bool) -> bytes:
    """Return *section* with each setting that pycmore can read as in a new project."""
    for each in _settings(section, micro):
        if each.read(section) is not None:
            section = each.reset(section)
    return section


def _settings(section: bytes, micro: bool) -> tuple[_Setting, ...]:
    """Return the settings of the program, or none if *section* is too short to have them."""
    if not section.startswith(b"EA-ATR") or len(section) <= _FRAME_AT:
        return ()
    return MICRO_SETTINGS if micro else EA9_SETTINGS
