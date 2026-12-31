"""The setting Data Type (DATATYPE), with which a number object reads and shows the number of its tag."""

from __future__ import annotations

from collections.abc import Sequence

from ..tags import Tag, TagDataType
from ._records import Property

DATATYPE = 0x267D
OCTAL, HEX = 2, 3

FORMATS = {
    TagDataType.SIGNED_INT_16: 0,
    TagDataType.SIGNED_INT_32: 0,
    TagDataType.BCD_INT_16: 4,
    TagDataType.BCD_INT_32: 4,
    TagDataType.FLOATING_PT_32: 5,
}
"""The number of each data type in DATATYPE, from Print.ini in the program folder of C-more Micro.

For an unsigned integer, C-more leaves the setting out. In the simulator of an EA3-T4CL, a missing one means an
unsigned integer. That of the EA9 editor showed whole numbers right without it.
"""


def number_format(tag: Tag) -> Property | None:
    """Return the setting for an object that shows the number of *tag*, or None if C-more leaves it out."""
    number = FORMATS.get(TagDataType(tag.data_type))
    return None if number is None else Property(DATATYPE, number)


def bcd_state(number: int, states: Sequence[int], *, cm5: bool) -> int | None:
    """Return the one of *states* that an object shows while its BCD tag holds *number*, or None.

    In a BCD tag, 60 has the bits of 96. The simulators of the EA9 editor and of an EA3-T4CL compare these bits with
    the state. That of C-more 9.03 reads the bits of each state as a BCD number, and shows the first state that then
    equals *number*. So with *cm5*, the states 10 to 15 show for 10 to 15 too.
    """
    if not cm5:
        code = int(str(number), 16)
        return code if code in states else None
    return next((state for state in states if _from_bcd(state) == number), None)


def is_bcd_code(state: int) -> bool:
    """Return whether a BCD tag can have the bits of *state*."""
    return f"{state:x}".isdecimal()


def _from_bcd(bits: int) -> int:
    """Return the number that *bits* mean as BCD. Each four of them are a digit, which can be more than 9 here."""
    return bits if bits < 16 else 10 * _from_bcd(bits >> 4) + bits % 16
