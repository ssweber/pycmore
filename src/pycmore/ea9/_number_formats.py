"""The setting Data Type (DATATYPE), with which a number object reads and shows the number of its tag."""

from __future__ import annotations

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
