"""Ask the rules for the PLC of a tag about its address: those of `_clicks`, of `_productivity` or of `_plcs`.

A PLC of another kind has no rules here. pycmore can only copy its tags.
"""

from __future__ import annotations

from types import ModuleType

from . import _clicks, _plcs, _productivity
from ._common import too_long
from .tags import CLICK_KINDS, KINDS, PRODUCTIVITY_KINDS, Cells, Place, Tag

#: The rules by the number of the driver.
_RULES: dict[int, ModuleType] = {
    **{KINDS[kind]: _clicks for kind in CLICK_KINDS},
    **{KINDS[kind]: _productivity for kind in PRODUCTIVITY_KINDS},
    **dict.fromkeys(_plcs.PLCS, _plcs),
}
#: The drivers of the PLCs that have rules.
PROTOCOLS = frozenset(_RULES)


def _rules(tag: Tag) -> ModuleType | None:
    return None if tag.device is None else _RULES.get(tag.device.protocol)


def check_address(tag: Tag) -> str | None:
    """Return why C-more would not take the address of *tag*, a tag of a PLC in `PROTOCOLS`, or None."""
    rules = _rules(tag)
    assert rules is not None
    return too_long(tag.address) or rules.check_address(tag)


def address_cells(tag: Tag) -> Cells:
    """Return how a project stores the address of *tag*, which `check_address` accepts. An internal tag has none."""
    rules = _rules(tag)
    return Cells("", "") if rules is None else rules.address_cells(tag)


def address_text(protocol: int, cells: Cells) -> str:
    """Return the address of *cells* in one text, for a PLC with the driver *protocol*.

    For a PLC with rules, an import of C-more accepts the text, and it is the one that C-more exports. The one
    exception is in `_plcs.address_text`. For any other PLC, no one has tested what an import does with a bit or a flag.
    """
    if protocol in _plcs.PLCS:
        return _plcs.address_text(protocol, cells)
    text = cells.memory + cells.address
    if cells.flag != _plcs.NONE:
        text += f".{cells.flag}"
    if cells.bit != _plcs.NONE:
        text += f"/{cells.bit:02}" if protocol in PROTOCOLS else f"/{cells.bit}"
    return text


def spelled(tag: Tag) -> str:
    """Return the address of *tag* as `address_text` writes it.

    An address that `check_address` refuses, or one of a PLC without rules, stays as it is. So does one of a CLICK.
    """
    rules = _rules(tag)
    if rules is None or rules is _clicks or too_long(tag.address):
        return tag.address
    return rules.spelled(tag)


def place(tag: Tag) -> Place | None:
    """Return where *tag* is in its PLC, or None for an internal tag and for an address that pycmore cannot read."""
    rules = _rules(tag)
    return None if rules is None or too_long(tag.address) else rules.place(tag)


def is_read_only(tag: Tag) -> bool:
    """Return whether the help of C-more says that a panel cannot write the address of *tag*."""
    rules = _rules(tag)
    return rules is not None and rules.is_read_only(tag)
