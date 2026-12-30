"""The password groups that can open a screen.

A project has eight groups, and each group has one password. The passwords belong to the project. pycmore never reads or
writes them, and a screen has only its groups.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import IntFlag
from typing import Literal, get_args

from ._values import word_list

PasswordGroup = Literal[
    "Managers",
    "Engineers",
    "Supervisors",
    "Maintenance",
    "Shift 1 Operators",
    "Shift 2 Operators",
    "Shift 3 Operators",
    "General",
]
"""The name of a password group, in the order of the dialog Screen Option."""

_QUOTED = [f'"{name}"' for name in get_args(PasswordGroup)]
_NO_NAME = (
    "password= names the groups that can open the screen. It is not the password itself, which you set in the project. "
    f"Use {word_list(_QUOTED, last=' or ')}. For several groups, pass a list of them."
)
NO_WINDOW_PASSWORD = "C-more 9.03 opens a window without a password."
"""Why a `Popup` has no groups. Its simulator showed this for a window whose screen had the option."""
NOT_FROM_START = "The start screen opens without one too, so open the window from another screen."
"""What to do besides ``password=`` to protect a window. pycmore cannot know which screen a CM5 shows at the start."""


class PasswordGroups(IntFlag):
    """The password groups that can open a screen. Without a group, the screen has no password.

    The number is byte 0 of `Screen.settings`.
    """

    MANAGERS = 0x01
    ENGINEERS = 0x02
    SUPERVISORS = 0x04
    MAINTENANCE = 0x08
    SHIFT_1_OPERATORS = 0x10
    SHIFT_2_OPERATORS = 0x20
    SHIFT_3_OPERATORS = 0x40
    GENERAL = 0x80

    @classmethod
    def of(cls, settings: bytes | None) -> PasswordGroups:
        """Return the groups of a screen with these *settings*."""
        return cls(settings[0] if settings else 0)

    @property
    def names(self) -> list[str]:
        """The names of the groups, in the order of the dialog."""
        return [name for name, group in _BY_NAME.items() if group in self]

    @property
    def argument(self) -> str:
        """The code that passes the groups to `Screen`, such as ``password="Managers"``."""
        names = ", ".join(f'"{name}"' for name in self.names)
        return f"password={names}" if len(self.names) == 1 else f"password=[{names}]"


NO_PASSWORD = PasswordGroups(0)
_BY_NAME = dict(zip(get_args(PasswordGroup), PasswordGroups, strict=True))
_BY_LETTERS = {name.casefold(): group for name, group in _BY_NAME.items()}


def password_groups(
    given: PasswordGroup | Sequence[PasswordGroup] | None, problems: list[str]
) -> PasswordGroups:
    """Return the groups that a caller names with ``password=``, or add what is wrong to *problems*.

    No problem shows what the caller passed, because it can be a password.
    """
    found = NO_PASSWORD
    if given is None:
        return found
    names: Sequence[object] = [given] if isinstance(given, str) else given
    if not isinstance(names, Sequence) or not names:
        problems.append(_NO_NAME)
        return found
    for name in names:
        group = _BY_LETTERS.get(name.casefold()) if isinstance(name, str) else None
        if group is None:
            problems.append(_NO_NAME)
            return NO_PASSWORD
        found |= group
    return found
