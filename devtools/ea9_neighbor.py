"""Say whether a device other than the user's panel has the address that the EA9 editor 6.80 saved.

DHCP can give the address to another device. So a run of the simulator of 6.80 calls `check` just before it
starts the editor. `check` reads the neighbor table of Windows and the registry. It contacts nothing, and no
message names an address.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path

import cmore_desktop as cd
import cmore_network

_COMMAND = (
    "Get-NetNeighbor | Select-Object IPAddress, LinkLayerAddress, @{n='State';e={\"$($_.State)\"}}"
    " | ConvertTo-Json -Compress"
)
_NO_DEVICE = {"", "000000000000", "FFFFFFFFFFFF"}


def neighbors() -> dict[str, str]:
    """Return the hardware address for each IP address in the neighbor table of Windows.

    An entry without a hardware address is left out, because no device answered there.
    """
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _COMMAND],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return known(json.loads(done.stdout or "[]"))


def known(rows: Iterable[Mapping[str, str | None]]) -> dict[str, str]:
    """Return the hardware address for each IP address in *rows*, the rows of ``Get-NetNeighbor``."""
    found = {}
    for row in rows:
        hardware = (row["LinkLayerAddress"] or "").replace("-", "").replace(":", "").upper()
        if hardware not in _NO_DEVICE:
            found[str(row["IPAddress"])] = hardware
    return found


def problem(saved: Iterable[str], allowed: Iterable[str], table: Mapping[str, str]) -> str:
    """Return why nothing may start, or an empty text.

    *saved* are the addresses that the editor saved, and *allowed* those of the panel. *table* is what
    `neighbors` returned. If a device has a saved address, it must be the device at another allowed address.
    """
    wanted = {address.strip() for address in saved if address.strip()}
    for address in wanted:
        device = table.get(address)
        if device is None:
            continue
        panels = {table[other] for other in allowed if other != address and other in table}
        if device not in panels:
            return (
                "A device has the address that the EA9 editor saved, and the neighbor table of Windows "
                "does not show that it is the user's panel. Nothing started. Ask the user."
            )
    return ""


def check(folder: Path) -> None:
    """Raise PanelNotAllowedError if `problem` finds one. *folder* has the list of the allowed panels."""
    version = cd._hidden.read_file_version(cd.EA9.exe)
    saved = cmore_network.saved_panels(version or ())
    if text := problem(saved.values(), cmore_network.allowed_addresses(folder), neighbors()):
        raise cmore_network.PanelNotAllowedError(text)
