"""Replace the alarms of a saved `.mgp` project, and leave every other part of it as it is.

`write_micro_alarms` does this from Python, and `pycmore push --alarms` from the command line. Both read the file with
`read_alarm_file` and write it with `replace_file`, which keeps a copy of the old file.

C-more Micro reads the file only when it opens the project. Its next save would write the old alarms over the ones from
here, and it says nothing. So nothing here writes while a C-more Micro is open.
"""

from __future__ import annotations

import os
import struct
import sys
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from ..live._cmore import pids_shown
from ..live._editors import MICRO as MICRO_EDITOR
from ..live._jet import JetError
from ..live._win32 import System, Win32System
from ..tags import CLICK_PROTOCOL, Tag, plc_of, same_plc
from ..tags import place as plc_place
from ._calls import When, tag_name
from ._checks import same_address
from ._container import MICRO, Container, format_container, parse_container
from ._devices import ProjectDevices
from ._micro import PANEL_TYPE_AT, PANELS
from ._micro_alarms import (
    MicroAlarm,
    OldAlarms,
    all_alarms,
    meaning,
    old_alarms,
    replaced_alarms,
)
from ._panels import PanelSize
from ._program import PROGRAMS
from ._values import shown
from ._warned import NOWHERE, Warned, flaw_of, issue
from .micro import (
    _ALARMS,
    _DATABASE,
    _base,
    _capitals,
    named_errors,
    read_devices_of,
    read_tables,
    read_tags,
)
from .project import _replace_file


class AlarmFileError(RuntimeError):
    """Raised when pycmore does not write the alarms, because the file could then lose a change of the user.

    `code` is "cmore_open", "no_check" if pycmore could not find out whether C-more Micro is open, or "file_changed".
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class AlarmFile:
    """An `.mgp` file as pycmore read it. `names` has the name of each tag by its TagID, with the system tags."""

    path: Path
    data: bytes
    container: Container
    project: ProjectDevices
    names: Mapping[int, str]
    tags: Mapping[str, Tag]
    old: OldAlarms

    @property
    def alarms(self) -> tuple[MicroAlarm, ...]:
        """The alarms in the order of their priority.

        Raises:
            ValueError: pycmore cannot read all of them.
        """
        if self.old.problems:
            raise ValueError("\n".join(self.old.problems))
        return tuple(replace(alarm, project=self.project) for alarm, _ in self.old.alarms)

    @property
    def fingerprint(self) -> str:
        """What `OldAlarms.fingerprint` returns for the alarms of the file."""
        return self.old.fingerprint

    @property
    def panel(self) -> PanelSize | None:
        """The size of the panel, or None if pycmore does not know the panel."""
        first = self.container.sections[0] or b""
        size = PANELS.get(struct.unpack_from("<H", first, PANEL_TYPE_AT)[0])
        return None if size is None else PanelSize(*size, micro=True)

    def meanings(self, alarms: Iterable[MicroAlarm]) -> list[tuple[Any, ...]]:
        """Return what `meaning` does for each of *alarms*, whose tags are in this project."""
        return [meaning(self._with_own_name(alarm), self.tags) for alarm in alarms]

    def with_alarms(self, alarms: Iterable[MicroAlarm]) -> tuple[bytes, list[str]]:
        """Return the bytes of the file with *alarms* instead of its own, and what the user should know.

        The condition of an alarm has the name of a tag of the project, in capitals or not. All other parts of the file
        stay as they are. Only the lengths and the offsets in the header and the checksum change. `Tag.Ref` stays too,
        as it does if a user changes an alarm in EA1-PGM 4.51. OK in the Tag Name Database counts the uses again.

        Raises:
            ValueError: `replaced_alarms` refuses the alarms, or the tag of an alarm is another one in the project.
        """
        alarms = [*alarms]
        problems = [*self._other_tags(alarms)]
        section = self.container.sections[_ALARMS] or b""
        try:
            section, notes = replaced_alarms(
                section,
                self.old,
                [self._with_own_name(alarm) for alarm in alarms],
                self.names,
                self.tags,
                self.panel,
            )
        except ValueError as error:
            problems.insert(0, str(error))
        if problems:
            raise ValueError("\n".join(problems))
        sections = list(self.container.sections)
        sections[_ALARMS] = section
        return format_container(replace(self.container, sections=tuple(sections)), MICRO), notes

    def _with_own_name(self, alarm: MicroAlarm) -> MicroAlarm:
        """Return *alarm* with the name of its tag as the project has it, which is in capitals."""
        condition = alarm.condition
        if not isinstance(condition, When) or (name := tag_name(condition.tag)) is None:
            return alarm
        names = self.names.values()
        own = name if name in names else _capitals(name)
        return replace(alarm, condition=replace(condition, tag=own)) if own in names else alarm

    def _other_tags(self, alarms: Sequence[MicroAlarm]) -> Iterator[str]:
        """Yield a problem for each of *alarms* whose tag has another type or address than that of the project.

        pycmore knows the tag of an alarm that has a `Tag`, or that a reader made from another project.
        """
        for number, alarm in enumerate(alarms, 1):
            tag = getattr(alarm.condition, "tag", None)
            name = tag_name(getattr(self._with_own_name(alarm).condition, "tag", None))
            if name is None or (own := self.tags.get(name)) is None:
                continue
            if not isinstance(tag, Tag):
                # A file that has replaced the one that pycmore read has the same path.
                tag = alarm.known_tags.get(name)
            if tag is None or (
                tag.data_type == own.data_type
                and (tag.address == own.address or same_address(tag, own))
                and same_plc(tag, own)
            ):
                continue
            yield (
                f"Alarm {number} {shown(alarm.text)}: its tag {name!r} is {_place(tag)}, and in this project it is "
                f"{_place(own)}. If you mean the tag of this project, make the alarm with its name, as in "
                f"MicroAlarm({shown(alarm.text)}, when({name!r}, ...))."
            )

    @property
    def tag_texts(self) -> dict[str, str]:
        """The type, the address and the PLC of each tag, by the name of the tag. Another text is another tag."""
        return {name: _tag_text(tag) for name, tag in self.tags.items()}

    def changed_tags(
        self, before: Mapping[str, str], alarms: Iterable[MicroAlarm]
    ) -> Iterator[str]:
        """Yield a text about each tag of *alarms* that is another one than in *before*, the `tag_texts` of a pull.

        A tag that *before* does not have is new in the project, so nothing says which one it was.
        """
        now = self.tag_texts
        found = (tag_name(self._with_own_name(alarm).condition.tag) for alarm in alarms)
        for name in dict.fromkeys(each for each in found if isinstance(each, str)):
            if name in before and name in self.names.values() and before[name] != now.get(name):
                yield f"{name} was {before[name]}, and now it is {now.get(name, 'a tag that pycmore cannot read')}"


def _tag_text(tag: Tag) -> str:
    """Return the type and the address of *tag*, and the name, the kind and the address of its PLC."""
    if (plc := plc_of(tag)) is None:
        return f"{tag.data_type}, internal"
    kind = plc.device.kind or f"driver {plc.device.protocol}"
    where = plc_place(plc.address)
    ip, station = plc.address
    # Two PLCs behind one gateway have the same IP address.
    if isinstance(ip, str) and station is not None:
        where += f", station {station}"
    return f"{tag.data_type} {tag.address} of {plc.device.name} ({kind}, {where})"


def _place(tag: Tag) -> str:
    """Return the type and the address of *tag* in words."""
    return (
        f"{tag.data_type} {tag.address} of {plc_of(tag)}"
        if tag.device
        else f"{tag.data_type}, internal"
    )


def read_alarm_file(path: Path) -> AlarmFile:
    """Read the `.mgp` file at *path* for a change of its alarms.

    Raises:
        ValueError: The file is not an `.mgp` project that pycmore can read.
        JetError: This is not Windows, or the Jet database of the tags cannot be read.
        OSError: The file cannot be read.
    """
    if path.suffix.lower() != ".mgp":
        raise ValueError(
            f"{path.name!r} does not end in .mgp, so it is no project of C-more Micro."
        )
    data = path.read_bytes()
    with named_errors(path):
        file = parse_container(data, MICRO)
        devices, rows, _, _ = read_tables(file.sections[_DATABASE], PROGRAMS[True])
    project, _ = read_devices_of(path, devices, micro=True)
    tags, names, _ = read_tags(rows, project)
    blank = _base(CLICK_PROTOCOL).sections[_ALARMS]
    assert blank is not None  # The base has it.
    old = old_alarms(file.sections[_ALARMS] or b"", blank, names)
    return AlarmFile(path, data, file, project, names, tags, old)


def open_note(system: System, path: Path) -> str | None:
    """Return when the file at *path* was last saved, if a person can have a C-more Micro open.

    Call it before you read the file. If C-more Micro saves the file in between, the note then names a time that is too
    early, and not one that is too late.

    Raises:
        OSError: The file cannot be read.
    """
    try:
        if not pids_shown(system, MICRO_EDITOR):
            return None
        start = "C-more Micro is open, and"
    except OSError:
        start = "pycmore could not find out whether C-more Micro is open."
    saved = datetime.fromtimestamp(path.stat().st_mtime)
    return (
        f"{start} {path.name} was last saved on {saved:%Y-%m-%d at %H:%M:%S}. Alarms changed in C-more Micro since "
        "then are not in it."
    )


def refuse_open(system: System, again: str) -> None:
    """Raise `AlarmFileError` if a person can have a C-more Micro open, or if pycmore cannot find that out.

    `pids_shown` says which ones count, and which one it cannot see.

    *again* is what the user has to run again, such as "the script".
    """
    try:
        pids = pids_shown(system, MICRO_EDITOR)
    except OSError as error:
        raise AlarmFileError(
            "no_check",
            f"pycmore could not find out whether C-more Micro is open, so it wrote nothing: {error}. Run {again} again.",
        ) from error
    if pids:
        raise AlarmFileError(
            "cmore_open",
            f"C-more Micro is open (process ID {', '.join(map(str, pids))}), so pycmore wrote nothing. Save your "
            f"project there, close C-more Micro and run {again} again. An open C-more Micro does not show pycmore "
            "whether you saved the alarms, and its next save would put the old ones back. If you see no C-more Micro, "
            "another user of this computer has it open.",
        )


def copy_path(path: Path) -> Path:
    """Return a path beside *path* for a copy of it. No file has this name yet, such as ``line3-old.mgp``."""
    number, name = 1, f"{path.stem}-old"
    while os.path.lexists(copy := path.with_name(f"{name}{path.suffix}")):
        number += 1
        name = f"{path.stem}-old{number}"
    return copy


def replace_file(file: AlarmFile, data: bytes, copy: Path, system: System, again: str) -> None:
    """Write *data* over *file*, after a copy of the old file to *copy*.

    If it raises, also after Ctrl+C, either the complete new file is at the path or the old one is as it was. A copy
    that it made stays, and a note of the error names it.

    Raises:
        AlarmFileError: C-more Micro is open, or the file is not as pycmore read it.
        OSError: The file cannot be written, or there is a file at *copy*.
    """

    copied = False

    def check() -> None:
        refuse_open(system, again)
        # This also fails if the file is read-only, or if another program does not let pycmore write to it.
        with file.path.open("r+b") as stream:
            now = stream.read()
        if now != file.data:
            raise AlarmFileError(
                "file_changed",
                f"{file.path} changed while pycmore ran, so pycmore wrote nothing. Run {again} again.",
            )

    def last_check() -> None:
        nonlocal copied
        check()
        _replace_file(copy, file.data, overwrite=False)
        copied = True
        # A copy to a slow drive takes time, in which somebody can save the project.
        check()

    try:
        _replace_file(file.path, data, last_check=last_check)
    except BaseException as error:
        if copied:
            error.add_note(copy_note(copy))
        raise


def copy_note(copy: Path) -> str:
    """Return the sentence that names a copy that is there after an error."""
    return f"Before that, pycmore copied the file, as it was when pycmore read it, to {copy}."


def write_micro_alarms(path: str | Path, alarms: Iterable[MicroAlarm]) -> Path | None:
    """Replace the alarms of the C-more Micro project at *path*, an `.mgp` file::

        alarms = list(read_micro("line3.mgp").alarms)
        alarms[0] = replace(alarms[0], text="Pump 1 fault")
        write_micro_alarms("line3.mgp", alarms)

    `replace` is that of `dataclasses`. **Save the project and close C-more Micro first.** It reads the file only when it
    opens the project, so a save there would put the old alarms back. This function refuses while a C-more Micro is open
    on this computer, whatever project it shows. It does not see one on another computer.

    *alarms* has all alarms that the project has afterwards, up to 16. The first one has the highest priority, and an
    alarm that is not in the list is deleted. The other parts of the project stay as they are. The tag of each condition
    must be in the project already. Your code can use small letters for its name.

    Before it changes the file, this function copies it to a new file beside it, such as ``line3-old.mgp``. It returns
    the path of the copy. It never replaces or deletes a copy. If the file has these alarms already, it writes nothing
    and returns None.

    An alarm that you did not change stays as it is, also if `write_micro` would refuse it. You get a warning for a new
    text that the panel shows only in part, and for a value that a changed alarm loses because its action was off.

    EA1-PGM 4.51 opened such files, and nobody has transferred one to a panel. Open the project and check the alarms
    under Setup > Alarm Control Setup.

    Raises:
        TypeError: *path* is not a path, or *alarms* is not a collection of `MicroAlarm` objects.
        ValueError: The file is not an `.mgp` project that pycmore can read, or an alarm is not valid. Or the file has an
            alarm that pycmore cannot read, and would lose. Each line of the message names one problem.
        RuntimeError: C-more Micro is open, or pycmore cannot find out whether it is. Or the alarms in the file changed
            after `read_micro` read *alarms*, or the file changed while this function ran. Or this is not Windows, or the
            Jet database of the tags cannot be read.
        OSError: The file cannot be read or written.

    If it raises, the file is as it was. Only after Ctrl+C, the complete new file can be there already. If pycmore had
    already copied the old file, a note of the error names the copy.
    """
    if not isinstance(path, str | os.PathLike):
        raise TypeError(
            "The first argument of write_micro_alarms is not a path. Pass the path of the file first and then the "
            'alarms, as in write_micro_alarms("line3.mgp", alarms).'
        )
    alarms = all_alarms(alarms)
    if sys.platform != "win32":
        raise JetError(
            "write_micro_alarms works only on Windows, because an .mgp file holds its tags in a Jet database.",
            nothing_written=True,
        )
    system = _system()
    refuse_open(system, "the script")
    file = read_alarm_file(Path(path))
    if any(
        alarm.project is not None
        and alarm.project.key == file.project.key
        and alarm.project.alarms != file.fingerprint
        for alarm in alarms
    ):
        raise AlarmFileError(
            "file_changed",
            f"The alarms in {file.path} changed after read_micro read them, so pycmore wrote nothing. Read them again "
            "and change those.",
        )
    data, notes = file.with_alarms(alarms)
    issue([Warned(NOWHERE, flaw_of(note, "file")) for note in notes], "write_micro_alarms", depth=1)
    if data == file.data:
        return None
    copy = copy_path(file.path)
    replace_file(file, data, copy, system, "the script")
    return copy


def _system() -> System:
    """Return what looks for an open C-more Micro. A test replaces it."""
    return Win32System()
