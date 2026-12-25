"""Describe the CLICK of an `.eap9` file, and read it from a workspace of `pycmore pull`.

C-more matches the tags of an import by the `DeviceID` of their device, and the devices by their
names. So the CLICK of the file needs both from the target project.
docs/research/screen-import-tags.md has the runs about this, and says which CLICKs they had.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..live._editors import MICRO
from ..live._jet import Param, Statement
from ..live._project import CLICK_PROTOCOL, CLICK_PROTOCOLS, SERIAL_CLICK_PROTOCOL, Device
from ..live._workspace import BASE_FILE, WorkspaceError, read_base
from ..tags import INTERNAL_DEVICE, Tag
from ._values import character_problem, shown

PLC_DEVICE = "DEV001"
"""The name of the CLICK in the base project."""
_NUMBER = 2  # Its `DeviceID`. The internal device has 1.
# `Device.DeviceID` is one byte. Jet stores 255 for a larger number and reports no error.
_MAX_NUMBER = 255
# The columns in which a CLICK on the serial port differs from the CLICK of the base. The values are
# those of the CLICK in `Managing Logging Devices.eap9`, a sample of the EA9 editor.
_SERIAL: Mapping[str, int | str] = {
    "Port": 1,
    "Addr": 1,
    "Baudrate": 38400,
    "DataBit": 8,
    "Parity": 2,
    "StopBit": 1,
    "PLCPort": "",
    "DataTimeout": 30,
    "PLCProtocol": 0,
    "PollTime": 3,
    "LinkSelector": 2,
    "AddressMode": 0,
    "Retries": 0,
}


@dataclass(frozen=True)
class Click:
    """The CLICK of a project.

    `name` is its device name in C-more. `number` is its `DeviceID` in the database of the project.
    `protocol` is 113 for a CLICK on Ethernet and 107 for one on the serial port.
    """

    name: str = PLC_DEVICE
    number: int = _NUMBER
    protocol: int = CLICK_PROTOCOL

    def problems(self) -> list[str]:
        """Return each reason why a file cannot have this CLICK."""
        found = []
        if not isinstance(self.name, str):
            found.append(f"name is {shown(self.name)}. Pass a str.")
        elif not self.name.strip() or self.name.casefold() == INTERNAL_DEVICE.casefold():
            found.append(f"name is {self.name!r}. Pass the name of the CLICK in C-more.")
        elif reason := character_problem(self.name):
            found.append(f"name is not valid. {reason}")
        if type(self.number) is not int or not _NUMBER <= self.number <= _MAX_NUMBER:
            found.append(
                f"number is {shown(self.number)}. It must be {_NUMBER} to {_MAX_NUMBER}. The "
                "internal device has the number 1."
            )
        if type(self.protocol) is not int or self.protocol not in CLICK_PROTOCOLS:
            found.append(
                f"protocol is {shown(self.protocol)}. It must be {CLICK_PROTOCOL} (Ethernet) or "
                f"{SERIAL_CLICK_PROTOCOL} (serial port)."
            )
        return [f"The CLICK of the file: {problem}" for problem in found]

    def devices(self) -> dict[str, Device]:
        """Return the devices of the file by name."""
        return {
            INTERNAL_DEVICE: Device(1, INTERNAL_DEVICE, 0),
            self.name: Device(self.number, self.name, self.protocol),
        }

    def statements(self) -> list[Statement]:
        """Return what turns the CLICK of the base project into this one."""
        if self == DEFAULT_CLICK:
            return []
        values: dict[str, Any] = {
            "DeviceID": self.number,
            "DeviceName": self.name,
            "Protocol": self.protocol,
        }
        if self.protocol == SERIAL_CLICK_PROTOCOL:
            values |= _SERIAL
        columns = ", ".join(f"[{column}] = ?" for column in values)
        params = [
            Param("VarWChar" if isinstance(value, str) else "Integer", value)
            for value in values.values()
        ]
        sql = f"UPDATE [Device] SET {columns} WHERE [DeviceID] = {_NUMBER}"
        return [Statement(sql, params)]


DEFAULT_CLICK = Click()
"""The CLICK of the base project."""


def _list(names: Iterable[str]) -> str:
    return " and ".join(repr(name) for name in names)


def workspace_click(folder: str | Path, tags: Iterable[Tag]) -> Click:
    """Return the CLICK that *tags* belong to in the project of the workspace *folder*.

    If every tag is internal, return the CLICK with the lowest number.

    Raises:
        WorkspaceError: *folder* is not a workspace, it is from an older pycmore, or its project is
            for C-more Micro, which cannot import the file. Or the project has no CLICK, or *tags* are
            not all on one CLICK of the project.
    """
    folder = Path(folder)
    base = read_base(folder)
    if base.editor == MICRO:
        raise WorkspaceError(
            [
                f"The project of {folder} is for {MICRO.product}, which cannot import an .eap9 file. "
                "Name the workspace of a CM5 or an EA9 project."
            ]
        )
    if base.devices is None or base.device_ids is None:
        raise WorkspaceError(
            [
                f"{folder / BASE_FILE} does not list the numbers of the devices, because an older "
                f"pycmore wrote it. Push your edits or discard them, then run pycmore pull {folder}."
            ]
        )
    numbers = base.device_ids
    clicks = {
        name: Click(name, numbers[name], protocol)
        for name, protocol in sorted(base.devices.items(), key=lambda d: numbers.get(d[0], 0))
        if protocol in CLICK_PROTOCOLS and name in numbers
    }
    used = list(dict.fromkeys((t.device_name, t.protocol_id) for t in tags if not t.is_internal))
    if not clicks:
        advice = "" if used else " Or leave workspace out, because every tag is internal."
        raise WorkspaceError(
            [
                f"The project of {folder} has no CLICK. Add one in C-more and run pycmore pull "
                f"{folder}.{advice}"
            ]
        )
    wrong = [
        device for device in used if device not in [(c.name, c.protocol) for c in clicks.values()]
    ]
    if wrong:
        have = ", ".join(f"device_name={n!r} and protocol_id={p}" for n, p in wrong)
        want = " or ".join(
            f"device_name={c.name!r} and protocol_id={c.protocol}" for c in clicks.values()
        )
        raise WorkspaceError(
            [
                f"There are tags with {have}. The project of {folder} has no such CLICK. Give the "
                f"tags {want}."
            ]
        )
    if len(used) > 1:
        raise WorkspaceError(
            [
                f"The tags are on the CLICKs {_list(name for name, _ in used)}. A file has one "
                "CLICK. Write a file for each CLICK, with only its tags and screens."
            ]
        )
    return clicks[used[0][0]] if used else next(iter(clicks.values()))
