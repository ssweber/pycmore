"""Ask the rules for the PLC of a tag about its address: those of `_clicks` or of `_productivity`.

A PLC of another kind has no rules here. pycmore can only copy its tags.
"""

from __future__ import annotations

from types import ModuleType

from . import _clicks, _productivity
from .tags import CLICK_KINDS, PRODUCTIVITY_KINDS, Cells, Place, Tag

_RULES = {**dict.fromkeys(CLICK_KINDS, _clicks), **dict.fromkeys(PRODUCTIVITY_KINDS, _productivity)}


def _rules(tag: Tag) -> ModuleType | None:
    return None if tag.device is None else _RULES.get(tag.device.kind)


def check_address(tag: Tag) -> str | None:
    """Return why C-more would not take the address of *tag*, a tag of a PLC that `Device` can make, or None."""
    rules = _rules(tag)
    assert rules is not None
    return rules.check_address(tag)


def address_cells(tag: Tag) -> Cells:
    """Return how a project stores the address of *tag*, which `check_address` accepts. An internal tag has none."""
    rules = _rules(tag)
    return Cells("", "") if rules is None else rules.address_cells(tag)


def place(tag: Tag) -> Place | None:
    """Return where *tag* is in its PLC, or None for an internal tag and for an address that pycmore cannot read."""
    rules = _rules(tag)
    return None if rules is None else rules.place(tag)


def is_read_only(tag: Tag) -> bool:
    """Return whether the help of C-more says that a panel cannot write the address of *tag*."""
    rules = _rules(tag)
    return rules is not None and rules.is_read_only(tag)
