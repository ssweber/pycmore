"""Say what differs between a project of C-more Micro and one of the EA9 editor, for the code that reads both.

`_container.Format` has the differences in the bytes of the files. The names and the values here are for the
people and the scripts that use a project after pycmore read it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ._container import EA9, MICRO, Format
from ._ea9_defaults import ea9_defaults
from ._fonts import EA9_FONTS, MICRO_FONTS, PanelFonts
from ._micro import micro_defaults
from ._object import StyledObject


@dataclass(frozen=True)
class Program:
    """The program that saved a project, and the functions of pycmore for its files."""

    name: str
    #: What the program calls itself in a message.
    editor: str
    form: Format
    reader: str
    writer: str
    fonts: PanelFonts
    #: Returns the defaults of the program for the fields of an object that are None and have an effect.
    defaults: Callable[[StyledObject], dict[str, Any]]


PROGRAMS: Mapping[bool, Program] = {
    True: Program(
        "C-more Micro", "EA1-PGM", MICRO, "read_micro", "write_micro", MICRO_FONTS, micro_defaults
    ),
    False: Program(
        "C-more", "the EA9 editor", EA9, "read_ea9", "write_ea9", EA9_FONTS, ea9_defaults
    ),
}
"""The program for each value of `PanelSize.micro` and `ProjectContents.micro`."""
