"""Define the desktop calls that the C-more runner makes, and their Win32 version.

The code that starts EA-PGM on a hidden desktop is in ``pycmore.live._hidden``. This module
extends its ``Desktop`` and ``Win32Desktop`` with what only the runner needs: more commands,
combo boxes, lists, crash records, the C-more lock and the dumps.

The runner drives EA-PGM only through ``Desktop``. EA-PGM is the program of C-more Programming
Software. ``EDITORS`` lists the programs that the runner accepts: C-more 9.03 for CM5 projects,
C-more 6.80 for EA9 projects, and EA1-PGM, the program of C-more Micro 4.51. Where this module
says EA-PGM, it means all three. Tests can then check the runner's rules against a fake. The
Win32 version (``Win32Desktop``) is thin: each method makes a few Win32 calls and decides
nothing.

``Win32Desktop`` starts EA-PGM on a desktop of its own that no one sees. It never shows a
window on the user's screen. ``Desktop`` checks these rules before ``Win32Desktop`` sends
anything:

- ``Desktop.launch`` refuses an EA-PGM whose file version is not that of its ``Editor``.
- ``Desktop.command`` sends a ``WM_COMMAND`` only if its id is in ``ALLOWED_COMMANDS``, or in
  ``MICRO_COMMANDS`` for EA1-PGM. An id can mean another command there. For EA-PGM 6.80, the
  list is ``EA9_COMMANDS``. An EA1-PGM that runs from a temporary copy of its program folder also
  gets the command Simulation (``MICRO_COPY_COMMANDS``). So does an EA-PGM 6.80 that runs from such
  a copy (``EA9_COPY_COMMANDS``).
- ``Desktop.press`` presses only a push button, split button, check box or radio button that
  MSAA reports as available and visible.
- ``Desktop.select`` selects an item only in a combo box that MSAA reports as available and
  visible, and only an item that the box lists once. The WM_COMMAND that it sends to the
  box's parent holds a code from ``ALLOWED_NOTIFICATIONS``.
- ``Desktop.select_in_list`` keeps the same rules for a list box. Its only notification is
  LBN_SELCHANGE.
- ``Desktop.select_row`` keeps the same rules for a list view. It sends only the keys Home and Down,
  and then reads which rows are selected.
- ``Desktop.command``, ``Desktop.press``, ``Desktop.select``, ``Desktop.select_in_list`` and
  ``Desktop.set_text`` refuse a window of a process that the desktop did not launch.
- ``Desktop.combo_box``, ``Desktop.list_box`` and ``Desktop.list_view_count`` send their
  messages only to a window of the matching class.

``cmore_session`` takes the C-more lock, launches EA-PGM and, when the ``with`` block ends,
ends EA-PGM with its child processes and frees the lock. It does so also on an error.
The lock has two slots, so two runs may go on at the same time (``CMORE_LIMIT``).
``StartTurn`` lets only one run start EA-PGM at a time. See ``CmoreLock`` for a run that needs
C-more alone. If a run was killed, the next ``CmoreLock`` that needs its slot takes the slot over,
and the next ``cmore_session`` deletes its temp folder. ``ended_runs`` says when.

A session may run while the user has C-more open. Sam ruled so on 2026-12-18. The session's
EA-PGM gets a temp folder of its own, so that its working folder is not next to the one that
holds the user's open project. That folder is ``CMv9 (<hwnd>)`` for 9.03, ``EA9 (<hwnd>)``
for 6.80 and ``C-more micro (<hwnd>)`` for EA1-PGM. ``cmore_session`` checks that the working
folder appeared there before it yields. The runner ends only processes that it launched, and
sends messages only to their windows.

EA1-PGM has no manifest that names an execution level. So Windows redirects what it writes in
its program folder to the user's ``VirtualStore`` folder, where the user's own EA1-PGM keeps
backups of projects. ``Win32Desktop`` turns that redirection off for the EA1-PGM that it starts,
before the process runs. Such a write then fails. Windows turns the redirection on again for a
process that EA1-PGM starts. So ``Desktop.check_processes`` raises if there is one. It cannot undo
what that process wrote before the check. It accepts only the simulator (``MICRO_CHILDREN``) that an
EA1-PGM in a temporary copy of the program folder started from that copy. An EA-PGM 6.80 that runs from
a copy may also start only the simulator of that copy (``EA9_CHILDREN``).

This module sends no control-specific message to a control unless the caller asks for it. A
live run in December 2026 crashed EA-PGM twice while a script sent combo box and list box
messages to every control of a dialog. ``Desktop.controls`` reads each control's text by
``WM_GETTEXT`` only.
"""

from __future__ import annotations

import ctypes
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from abc import abstractmethod
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, closing, contextmanager, nullcontext
from ctypes import wintypes
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import cmore_network
import ea9_neighbor
import ended_runs
from ended_runs import PROCESS_QUERY_LIMITED_INFORMATION

from pycmore.live import _hidden
from pycmore.live._editors import (  # noqa: F401
    CM5,
    EA9,
    EA_PGM,
    EDITORS,
    MICRO,
    PROGRAMS,
    SUPPORTED_VERSION,
    Editor,
)

# Scripts read these names from this module, so it imports them all. It does not import the
# timeouts or _delete_tree: a test must replace those in _hidden, where the code reads them.
from pycmore.live._hidden import (  # noqa: F401
    BM_CLICK,
    CLOSE_PROJECT,
    COINIT_MULTITHREADED,
    CREATE_SUSPENDED,
    CREATE_UNICODE_ENVIRONMENT,
    GENERIC_ALL,
    GW_OWNER,
    JOB_OBJECT_BASIC_PROCESS_ID_LIST,
    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    OBJID_CLIENT,
    OPEN_PROJECT,
    PRESSABLE_ROLES,
    PW_RENDERFULLCONTENT,
    ROLE_CHECKBUTTON,
    ROLE_PUSHBUTTON,
    ROLE_RADIOBUTTON,
    ROLE_SPLITBUTTON,
    SAVE_PROJECT_AS,
    SMTO_ABORTIFHUNG,
    STATE_CHECKED,
    STATE_INVISIBLE,
    STATE_SELECTED,
    STATE_UNAVAILABLE,
    TH32CS_SNAPPROCESS,
    VT_I4,
    WAIT_OBJECT_0,
    WM_COMMAND,
    WM_GETTEXT,
    WM_GETTEXTLENGTH,
    WM_NULL,
    WM_SETTEXT,
    Accessible,
    CmoreRunningError,
    Control,
    DesktopError,
    ForbiddenCommandError,
    ForeignWindowError,
    IsolationError,
    Pressed,
    PressRefusedError,
    VersionError,
    Window,
    _on_desktop_thread,
    check_version,
    environment_block,
    is_class,
    read_file_version,
)
from pycmore.live._session import is_main

# EA-PGM's command ids. Except for Import Project Data and the two Language Edit ids, each is
# in EA-PGM.exe's string table, with the same id in 9.03 and in 6.80. No run has sent the two
# Language Edit ids to 6.80. The ids of Open Project, Close Project and Save Project As are in _hidden.
# From the File menu in the resources of EA-PGM.exe 9.03 and 6.80. Runs in December 2026 opened the
# dialog with it in both.
IMPORT_PROJECT_DATA = 40297
SAVE_PROJECT = 40364
TAG_NAME_DATABASE = 40396
MESSAGE_DATABASE = 40397
EVENT_MANAGER = 40398
LANGUAGE = 40407
DUPLICATE_SCREEN = 40340
# From the Screen menu in the resources of EA-PGM.exe 9.03 and 6.80, and of EA1-PGM.exe 4.51.
# ``renumber_screens.py`` sends both to a copy of a project in --out, and Delete Screen only to the
# last two programs. They change a project only in the memory of the program until Save Project As.
RENAME_SCREEN = 40218
DELETE_SCREEN = 40219
# From the Screen menu in the resources of EA-PGM.exe 9.03 and 6.80, and of EA1-PGM.exe 4.51. ``screen_password.py``
# sets the password option of a screen in a copy of a project in --out, and ``password_groups.py`` reads it. OK changes
# the project only in the memory of the program until Save Project As.
SCREEN_OPTION = 40223
# From the Setup menu in the resources of EA-PGM.exe 9.03 and 6.80, and of EA1-PGM.exe 4.51. The dialog has the names and
# the passwords of the password groups. ``password_groups.py`` and ``micro_passwords.py`` open it only in a project that
# the run made, or in a copy of a blank fixture. They rename a group, or set a made-up password. A test then enters that
# password in the simulator. OK changes the project only in the memory of the program until Save Project As.
CONFIGURE_PASSWORD = 40406
# Language Edit's Import and Export are only in the File menu. UIA and MSAA do not see that
# menu, and the string table does not name these ids. They come from a live run in December
# 2026 that opened both dialogs with them.
LANGUAGE_IMPORT = 40369
LANGUAGE_EXPORT = 40376
# From the File menu in the resources of EA-PGM.exe 9.03. In EA1-PGM, Simulation is 40324.
SIMULATION = 40325

ALLOWED_COMMANDS = {
    OPEN_PROJECT: "Open Project",
    CLOSE_PROJECT: "Close Project",
    IMPORT_PROJECT_DATA: "Import Project Data",
    # Not Save Project: it also copies the project as it was before the save to
    # Documents\AutomationDirect\C-moreCM5\Backup\<name>.cmbk, outside --out. Save Project As
    # left no .cmbk after the pipeline runs.
    SAVE_PROJECT_AS: "Save Project As",
    TAG_NAME_DATABASE: "Tag Name Database",
    MESSAGE_DATABASE: "Message Database",
    EVENT_MANAGER: "Event Manager",
    LANGUAGE: "Language",
    DUPLICATE_SCREEN: "Duplicate Screen",
    RENAME_SCREEN: "Rename Screen",
    SCREEN_OPTION: "Screen Option",
    CONFIGURE_PASSWORD: "Configure Password",
    LANGUAGE_IMPORT: "Language Edit Import",
    LANGUAGE_EXPORT: "Language Edit Export",
    SIMULATION: "Simulation",
}

# The commands for EA-PGM 6.80. The installed one never gets Simulation. The Tag Name Database
# and the Message Database, also when Cancel closes them, store their size, columns, sorting and
# filter in the user's registry. An export stores its folder there. The user allowed both for hidden
# runs on December 24, 2026.
EA9_COMMANDS = {id_: name for id_, name in ALLOWED_COMMANDS.items() if id_ != SIMULATION} | {
    DELETE_SCREEN: "Delete Screen",
}

# The commands for an EA-PGM 6.80 that runs from a temporary copy of its program folder. Its simulator has no
# manifest that names an execution level. So Windows would redirect what the installed one writes in the
# program folder to the user's VirtualStore folder. In the menus of EA-PGM.exe 6.80, Simulation has the id
# that it has in 9.03. On December 30, 2026, the user approved this simulator for hidden runs of projects that
# pycmore made.
EA9_COPY_COMMANDS = EA9_COMMANDS | {SIMULATION: "Simulation"}

# From File > Export of EA1-PGM 4.51. In the runs of December 2026, these exports changed no file
# and no registry value of the user.
MICRO_EXPORT_TAGS = 40371
MICRO_EXPORT_MESSAGES = 40372
MICRO_EXPORT_ALARMS = 40439
# From the Database menu of EA1-PGM 4.51. In EA-PGM, this id is the Event Manager.
MICRO_MESSAGE_DATABASE = 40398
# From the Setup menu of EA1-PGM 4.51. ``micro_alarms`` makes the alarms of a fixture in this dialog,
# because no import brings them into a project.
MICRO_ALARM_SETUP = 40440

# From the Database menu of EA1-PGM 4.51. A user who has imported new screens deletes the old ones, and
# only EA1-PGM can say what that does to the tags. ``micro_delete_screens.py`` opens the Tag Name Database of a
# copy of a project in --out. Its OK changes the project only in the memory of EA1-PGM until Save Project As.
MICRO_TAG_NAME_DATABASE = MICRO.tag_name_database

# From the Setup menu of EA1-PGM 4.51. `spike/micro/save_question.py` closes the dialog without a
# change, to see whether EA1-PGM then asks to save.
MICRO_PANEL_MANAGER = 40404
# From the File menu of EA1-PGM 4.51. `push` and `undo` press its OK, so that EA1-PGM asks to save.
MICRO_PROJECT_OPTION = 40438

# The commands for EA1-PGM. The ids are in the menus of EA1-PGM.exe 4.51. Other ids of
# ALLOWED_COMMANDS mean something else there: 40397 is its Tag Name Database, and 40396 is its Tag
# Cross Reference.
MICRO_COMMANDS = {
    OPEN_PROJECT: "Open Project",
    CLOSE_PROJECT: "Close Project",
    IMPORT_PROJECT_DATA: "Import Project Data",
    SAVE_PROJECT_AS: "Save Project As",
    MICRO_EXPORT_TAGS: "Export Tag Name Database",
    MICRO_EXPORT_MESSAGES: "Export Message Database",
    MICRO_EXPORT_ALARMS: "Export Alarm Message",
    MICRO_MESSAGE_DATABASE: "Message Database",
    DELETE_SCREEN: "Delete Screen",
    RENAME_SCREEN: "Rename Screen",
    MICRO_TAG_NAME_DATABASE: "Tag Name Database",
    MICRO_ALARM_SETUP: "Alarm Control Setup",
    MICRO_PANEL_MANAGER: "Panel Manager",
    MICRO_PROJECT_OPTION: "Project Option",
    SCREEN_OPTION: "Screen Option",
    CONFIGURE_PASSWORD: "Configure Password",
}

# From File > Import of EA1-PGM 4.51. `tests/test_cli_micro_live.py` compares the rows of
# `pycmore push` with those of these two imports, and no other run needs them. They change the open
# project, and their button Import stores the folder of the file in the user's registry. The user
# allowed that for hidden runs on December 24, 2026. A desktop sends them only if its
# ``table_imports`` is True.
MICRO_IMPORT_TAGS = 40366
MICRO_IMPORT_MESSAGES = 40298
MICRO_IMPORT_COMMANDS = MICRO_COMMANDS | {
    MICRO_IMPORT_TAGS: "Import Tag Name Database",
    MICRO_IMPORT_MESSAGES: "Import Message Database",
}

# The commands for an EA1-PGM that runs from a temporary copy of its program folder. The user
# approved the simulator of C-more Micro only from such a copy. ``micro_copy`` makes it.
MICRO_SIMULATION = 40324
MICRO_COPY_COMMANDS = MICRO_COMMANDS | {MICRO_SIMULATION: "Simulation"}

# The notification codes that ``Desktop.select`` may send to a combo box's parent in a
# WM_COMMAND. ``ALLOWED_COMMANDS`` lists the menu commands, and this table lists the
# notifications. CBN_SELCHANGE is the code that a combo box sends when a user picks an item.
CBN_SELCHANGE = 1
ALLOWED_NOTIFICATIONS = {CBN_SELCHANGE: "CBN_SELCHANGE"}

# Commands that talk to a panel, change a project for good or write outside --out.
# ``check_command`` names them when it refuses one. The names are from EA-PGM.exe's string
# table.
_NEVER = {
    SAVE_PROJECT: "Save Project",
    40244: "Update Firmware",
    40292: "Save as Protected",
    40302: "Project Transfer",
    40324: "Save the active screen",
    40445: "Read From Panel",
    40520: "Change Panel IP/Name",
}
# The same for EA1-PGM. The names are from its menus.
_MICRO_NEVER = {
    SAVE_PROJECT: "Save Project",
    40244: "Update Firmware",
    40292: "Save Project As Protected",
    40302: "Project Transfer",
    MICRO_SIMULATION: "Simulation",
    40423: "Panel Information",
    40444: "Read From Panel",
    40449: "Change Panel IP/Name",
}

# The code that a list box sends to its parent when a user picks an item.
LBN_SELCHANGE = 1

# ``Desktop.select`` selects items only in a control with the first role, and
# ``Desktop.select_in_list`` only in a control with the second one.
ROLE_COMBOBOX = 46
ROLE_LIST = 33


# The programs of the simulator, by their names in lower case. Only an EA1-PGM that runs from a copy
# of its program folder may start them, and only from that copy. Windows would redirect what the
# installed ones write to the user's VirtualStore folder.
MICRO_CHILDREN = frozenset({"ea3_t4cl.exe", "ea3_t6cl.exe", "panel.exe"})
# The same for an EA-PGM 6.80 that runs from a copy of its program folder.
EA9_CHILDREN = frozenset({"ea-run.exe"})


class ExtraProcessError(DesktopError):
    """Raised when EA1-PGM, or an EA-PGM 6.80 in a copy of its program folder, started a process that it may
    not start (``MICRO_CHILDREN``, ``EA9_CHILDREN``)."""


class SelectRefusedError(RuntimeError):
    """Raised when ``Desktop.select``, ``Desktop.select_in_list`` or ``Desktop.select_row`` refuses to
    select an item, or if ``Desktop.select_row`` did not select the row."""


class LockHeldError(RuntimeError):
    """Raised when other runs hold every slot of the C-more lock that this run could use."""


def is_copy(exe: Path, editor: Editor) -> bool:
    """Return whether *exe* is an EA1-PGM or an EA-PGM 6.80 in a copy of its program folder in the temp
    folder."""
    if editor not in (MICRO, EA9):
        return False
    return Path(exe).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve())


def _commands(
    editor: Editor, copied: bool = False, table_imports: bool = False
) -> tuple[str, dict[int, str]]:
    """Return the commands that the runner may send to *editor*, and the name of that list."""
    if editor == MICRO and copied:
        return "MICRO_COPY_COMMANDS", MICRO_COPY_COMMANDS
    if editor == MICRO and table_imports:
        return "MICRO_IMPORT_COMMANDS", MICRO_IMPORT_COMMANDS
    if editor == MICRO:
        return "MICRO_COMMANDS", MICRO_COMMANDS
    if editor == EA9 and copied:
        return "EA9_COPY_COMMANDS", EA9_COPY_COMMANDS
    if editor == EA9:
        return "EA9_COMMANDS", EA9_COMMANDS
    return "ALLOWED_COMMANDS", ALLOWED_COMMANDS


def check_command(
    command_id: int, editor: Editor = CM5, copied: bool = False, table_imports: bool = False
) -> str:
    """Return the name of *command_id* if the runner may send it to *editor*.

    *copied* says whether the program runs from a copy of its program folder, and *table_imports*
    whether the run may import tags and messages from a file into EA1-PGM. Raise
    ForbiddenCommandError if the runner may not send the command.
    """
    listed, commands = _commands(editor, copied, table_imports)
    name = commands.get(command_id)
    if name is None:
        never = _MICRO_NEVER if editor == MICRO else _NEVER
        what = never.get(command_id, "a command with no name in the runner")
        raise ForbiddenCommandError(
            f"The runner refused to send WM_COMMAND {command_id} ({what}). "
            f"It sends only the commands in {listed}."
        )
    return name


@dataclass(frozen=True)
class Selected:
    """The result of ``Desktop.select``.

    *items* and *before* are the combo box's items and its selected index before the
    selection. *answered* is True if the box and its parent answered within the timeout.
    *after* is the selected index and the box's text that the desktop read back, or None if
    it could not read them.
    """

    items: tuple[str, ...]
    before: int
    answered: bool
    after: tuple[int, str | None] | None


@dataclass(frozen=True)
class Crash:
    """A crash of a process, as Windows' Application log records it (Application Error 1000).

    *time* is the event's time in UTC, such as ``2026-12-17T22:22:05Z``. *module* is the file
    name of the module that faulted, *offset* the offset of the fault in it, and
    *exception_code* the exception, such as ``c0000005`` for an access violation. The record
    holds no path, no user and no machine name.
    """

    time: str
    pid: int
    app: str
    app_version: str
    module: str
    module_version: str
    exception_code: str
    offset: str


_EVENT_NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"


def parse_crashes(text: str) -> list[Crash]:
    """Return the crashes in *text*, the XML of Application Error events that ``wevtutil qe
    /f:xml`` printed.

    wevtutil prints one ``<Event>`` element after another with no root element. An event
    whose ``ProcessId`` is not a number is left out.
    """
    root = ElementTree.fromstring(f"<Events>{text}</Events>")
    crashes = []
    for event in root.iter(f"{_EVENT_NS}Event"):
        created = event.find(f"{_EVENT_NS}System/{_EVENT_NS}TimeCreated")
        stamp = created.get("SystemTime", "") if created is not None else ""
        data = {
            item.get("Name"): item.text or ""
            for item in event.iter(f"{_EVENT_NS}Data")
            if item.get("Name")
        }
        try:
            pid = int(data.get("ProcessId", ""), 0)
        except ValueError:
            continue
        crashes.append(
            Crash(
                time=stamp.split(".")[0].rstrip("Z") + "Z" if stamp else "",
                pid=pid,
                app=data.get("AppName", ""),
                app_version=data.get("AppVersion", ""),
                module=data.get("ModuleName", ""),
                module_version=data.get("ModuleVersion", ""),
                exception_code=data.get("ExceptionCode", ""),
                offset=data.get("FaultingOffset", ""),
            )
        )
    return crashes


def application_crashes(since: datetime) -> list[Crash]:
    """Return every crash that Windows' Application log recorded at or after *since*.

    *since* must be aware of its time zone. The function runs ``wevtutil``, which reads the
    log without administrator rights. It raises DesktopError if wevtutil fails.
    """
    stamp = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    query = (
        "*[System[Provider[@Name='Application Error'] and (EventID=1000) and "
        f"TimeCreated[@SystemTime>='{stamp}']]]"
    )
    try:
        done = subprocess.run(
            ["wevtutil", "qe", "Application", f"/q:{query}", "/f:xml"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise DesktopError(f"wevtutil could not read the Application log: {exc}") from exc
    return parse_crashes(done.stdout)


class Desktop(_hidden.Desktop):
    """What the runner may do on the desktop."""

    allowed_commands = ALLOWED_COMMANDS
    #: The program that ``launch`` started, or CM5 before ``launch``.
    editor: Editor = CM5
    #: The folder of the copy that EA1-PGM or EA-PGM 6.80 runs from, or None.
    copy: Path | None = None
    #: Whether this desktop may import tags and messages from a file into EA1-PGM.
    table_imports = False
    #: The watch over the network connections. ``cmore_session`` sets it.
    watch: cmore_network.Watch | None = None
    _children: frozenset[int] = frozenset()
    _from_copy: frozenset[int] = frozenset()

    def launch(self, exe: Path, temp: Path, editor: Editor = CM5) -> int:
        """Start *exe* as the base class does, and accept only the commands of *editor*.

        Raise PanelNotAllowedError, before anything starts, if EA-PGM 9.03 or 6.80 has saved the address
        of a panel that the user did not allow, or if the watch cannot read the connections. For 6.80, also
        raise it if another device has the address of that panel, as ``ea9_neighbor`` says. Raise
        AllowFileError if it cannot read which panels are allowed. ``cmore_network`` says why.

        Write into *temp* that this run made it, so that a later run can delete it.
        """
        self.editor = editor
        self.copy = exe.resolve().parent if is_copy(exe, editor) else None
        self.allowed_commands = _commands(editor, self.copy is not None, self.table_imports)[1]
        if self.watch is not None:
            folder = self.watch.folder
            allowed = cmore_network.allowed_addresses(folder)
            if editor in (CM5, EA9):
                saved = self.saved_panels(exe)
                cmore_network.check_saved(saved, allowed, folder)
                if editor == EA9 and any(address.strip() for address in saved.values()):
                    ea9_neighbor.check(saved.values(), allowed, self.neighbors())
            self.watch.start(allowed, self.connections, self._end_all)
        ended_runs.mark_temp_folder(temp)
        return super().launch(exe, temp, editor)

    def saved_panels(self, exe: Path) -> dict[str, str]:
        """Return what *exe* has saved for each panel. Only ``Win32Desktop`` reads it."""
        return {}

    def neighbors(self) -> dict[str, str]:
        """Return the hardware address for each IP address in the neighbor table of Windows. Only
        ``Win32Desktop`` reads it."""
        return {}

    def connections(self) -> set[cmore_network.Connection]:
        """Return each connection of a process of this desktop to another computer. Only
        ``Win32Desktop`` reads them."""
        return set()

    def _end_processes(self) -> None:
        """End every process of this desktop. The thread of the watch calls it."""
        self.shutdown()

    def _end_all(self) -> bool:
        """End every process of this desktop, and return whether all have ended."""
        self._end_processes()
        return self.all_ended()

    def check_processes(self) -> None:
        """Raise ExtraProcessError if EA1-PGM started a process that it may not start, also if that
        process has ended. ``MICRO_CHILDREN`` lists those that it may start from a copy of its
        program folder. An EA-PGM 6.80 that runs from a copy may start only those in ``EA9_CHILDREN``.
        For the other programs, do nothing."""
        if self.editor != MICRO and self.copy is None:
            return
        running, started = self._child_processes()
        self._children = self._children.union(running)
        found = [
            f"{name} (pid {pid})"
            for pid, name in sorted(running.items())
            if not self._of_the_copy(pid, name)
        ]
        if not found and started > len(self._children):
            found = ["a process that ended before the runner could read its name"]
        if found:
            raise ExtraProcessError(
                f"{self.editor.exe_name} started {', '.join(found)}. Windows can redirect what such a process "
                "writes to the user's VirtualStore folder, so the run stops."
            )

    def _of_the_copy(self, pid: int, name: str) -> bool:
        """Return whether the process *pid* is a simulator that runs from the copy."""
        if self.copy is None:
            return False
        micro = self.editor == MICRO
        if name.casefold() not in (MICRO_CHILDREN if micro else EA9_CHILDREN):
            return False
        if pid not in self._from_copy:  # Its path is not known any more once it has ended.
            path = self.program_path(pid)
            if path is None or path.resolve().parent != (
                self.copy / "Simulator" if micro else self.copy
            ):
                return False
            self._from_copy = self._from_copy | {pid}
        return True

    def program_path(self, pid: int) -> Path | None:
        """Return the path of the program of the process *pid*, or None. Only ``Win32Desktop`` reads
        it."""
        return None

    def command(self, hwnd: int, command_id: int) -> str:
        """Post WM_COMMAND *command_id* to *hwnd* and return the command's name.

        ``check_command`` comes first, because its message names the command that it refuses. If
        the watch over the connections has found a problem, raise PanelNotAllowedError.
        """
        check_command(command_id, self.editor, self.copy is not None, self.table_imports)
        if self.watch is not None:
            self.watch.check()
        return super().command(hwnd, command_id)

    def select(self, hwnd: int, text: str, notification: int = CBN_SELCHANGE) -> Selected:
        """Select the item *text* in the combo box *hwnd* and read the box back.

        This is the only way the runner changes a combo box. ``Win32Desktop`` sends
        CB_SETCURSEL to the box. Then it sends its parent the WM_COMMAND that the box sends
        when a user picks an item: the code *notification* with the box's id and handle.
        That WM_COMMAND goes only to the box's parent. If *text* is already selected, it
        sends nothing.

        Before it sends anything, it raises SelectRefusedError in these cases:

        - *notification* is not in ``ALLOWED_NOTIFICATIONS``.
        - *hwnd* belongs to a process that this desktop did not launch.
        - *hwnd*'s class is not a combo box, or its MSAA role is not a combo box.
        - MSAA cannot read the box, or reports it unavailable or invisible.
        - The box cannot be read, or it does not list *text* exactly once.

        The caller checks ``Selected.after``.
        """
        if notification not in ALLOWED_NOTIFICATIONS:
            raise SelectRefusedError(
                f"Refused to select {text!r} in {hwnd:#x}: the notification code "
                f"{notification} is not in ALLOWED_NOTIFICATIONS."
            )
        self._check_box(hwnd, text, "combobox", ROLE_COMBOBOX, "combo box")
        items, before = self._check_items(hwnd, text, self._combo_box(hwnd))
        index = items.index(text)
        answered = True
        if before != index:
            answered = self._select(hwnd, index, notification)
        box = self._combo_box(hwnd)
        after = None if box is None else (box[1], self.read_text(hwnd))
        return Selected(items=tuple(items), before=before, answered=answered, after=after)

    def select_in_list(self, hwnd: int, text: str) -> bool:
        """Select the item *text* in the list box *hwnd* and return whether the list shows it as
        selected.

        In a list that allows more than one selection, the other items keep their state.
        ``Win32Desktop`` sends the message that selects the item, and then the parent of the
        list the WM_COMMAND with LBN_SELCHANGE. If *text* is already selected, it sends nothing.
        The checks before that are those of ``select``, for a list box.
        """
        self._check_box(hwnd, text, "listbox", ROLE_LIST, "list box")
        items, _ = self._check_items(hwnd, text, self._list_box(hwnd))
        index = items.index(text)
        if self._list_selected(hwnd, index):
            return True
        return self._select_in_list(hwnd, index) and self._list_selected(hwnd, index)

    def _check_box(self, hwnd: int, text: str, cls: str, role: int, what: str) -> None:
        """Raise SelectRefusedError unless *hwnd* is a usable *what* of a launched process."""
        self._check_owner(hwnd, SelectRefusedError, "select an item in")
        refused = f"Refused to select {text!r} in {hwnd:#x}: "
        if not is_class(self.class_name(hwnd), cls):
            raise SelectRefusedError(
                f"{refused}its class is {self.class_name(hwnd)!r}, not a {what}."
            )
        state = self.accessible(hwnd)
        if state is None:
            raise SelectRefusedError(f"{refused}MSAA cannot read it.")
        if state.unavailable or state.invisible:
            why = "unavailable" if state.unavailable else "invisible"
            raise SelectRefusedError(f"{refused}MSAA reports it {why}.")
        if state.role != role:
            raise SelectRefusedError(f"{refused}its MSAA role is {state.role}, not a {what}.")

    @staticmethod
    def _check_items(
        hwnd: int, text: str, box: tuple[list[str], int] | None
    ) -> tuple[list[str], int]:
        """Return *box*, or raise SelectRefusedError unless it lists *text* exactly once."""
        refused = f"Refused to select {text!r} in {hwnd:#x}: "
        if box is None:
            raise SelectRefusedError(f"{refused}the box did not answer.")
        items, _ = box
        if items.count(text) != 1:
            raise SelectRefusedError(
                f"{refused}the box lists it {items.count(text)} times. Its items are {items}."
            )
        return box

    def combo_box(self, hwnd: int) -> tuple[list[str], int] | None:
        """Return a combo box's items (CB_GETLBTEXT) and its selected index (CB_GETCURSEL, -1
        for none). It only reads.

        Return None if *hwnd* does not answer. Also return None, and send nothing, if *hwnd* is
        not a combo box.
        """
        if not is_class(self.class_name(hwnd), "combobox"):
            return None
        return self._combo_box(hwnd)

    def list_box(self, hwnd: int) -> tuple[list[str], int] | None:
        """Return a list box's items (LB_GETTEXT) and its selected index (LB_GETCURSEL, -1 for
        none). It only reads.

        Return None if *hwnd* does not answer. Also return None, and send nothing, if *hwnd* is
        not a list box.
        """
        if not is_class(self.class_name(hwnd), "listbox"):
            return None
        return self._list_box(hwnd)

    def list_view_count(self, hwnd: int) -> int | None:
        """Return a list view's LVM_GETITEMCOUNT.

        Return None if *hwnd* does not answer. Also return None, and send nothing, if *hwnd* is
        not a list view.
        """
        if not is_class(self.class_name(hwnd), "syslistview32"):
            return None
        return self._list_view_count(hwnd)

    def select_row(self, hwnd: int, index: int) -> None:
        """Select the row *index* of a list view, from 0, with the Home key and the Down key.

        ``Win32Desktop`` sends the keys to the list view itself, so no window needs the focus. Raise
        SelectRefusedError if *hwnd* is not a list view of a launched process, if MSAA reports it
        unavailable or invisible, if it has no such row, or if another row, or more than this one, is
        selected after the keys.
        """
        self._check_box(hwnd, f"row {index}", "syslistview32", ROLE_LIST, "list view")
        count = self._list_view_count(hwnd)
        if count is None or not 0 <= index < count:
            raise SelectRefusedError(
                f"Refused to select row {index} in {hwnd:#x}: the list has {count} rows."
            )
        self._select_row(hwnd, index)
        if (selected := self._selected_rows(hwnd)) != (1, index):
            raise SelectRefusedError(
                f"The list {hwnd:#x} did not select only row {index}. Its count of selected rows and "
                f"the first of them are {selected}."
            )

    @abstractmethod
    def _select_row(self, hwnd: int, index: int) -> None:
        """Send the list view *hwnd* the Home key, and the Down key *index* times."""

    @abstractmethod
    def _selected_rows(self, hwnd: int) -> tuple[int, int] | None:
        """Return how many rows of the list view *hwnd* are selected (LVM_GETSELECTEDCOUNT), and the
        first of them (LVM_GETNEXTITEM, -1 for none). Return None if it does not answer."""

    @abstractmethod
    def _child_processes(self) -> tuple[dict[int, str], int]:
        """Return the pid and the program name of each process that runs in the job besides the
        launched ones, and how many such processes the job has had, with those that ended."""

    @abstractmethod
    def _select_in_list(self, hwnd: int, index: int) -> bool:
        """Select item *index* in the list box *hwnd*, send its parent the WM_COMMAND with
        LBN_SELCHANGE, and return whether both answered."""

    @abstractmethod
    def _list_selected(self, hwnd: int, index: int) -> bool:
        """Return whether item *index* of the list box *hwnd* is selected (LB_GETSEL)."""

    @abstractmethod
    def _select(self, hwnd: int, index: int, notification: int) -> bool:
        """Select item *index* in the combo box *hwnd*, send its parent the WM_COMMAND with
        the code *notification*, and return whether both answered."""

    @abstractmethod
    def _combo_box(self, hwnd: int) -> tuple[list[str], int] | None: ...

    @abstractmethod
    def _list_box(self, hwnd: int) -> tuple[list[str], int] | None: ...

    @abstractmethod
    def _list_view_count(self, hwnd: int) -> int | None: ...

    @abstractmethod
    def crashes(self, pid: int, since: datetime) -> list[Crash]:
        """Return the crashes of the process *pid* that Windows' Application log recorded at
        or after *since*."""


# ---------------------------------------------------------------------------
# The C-more lock


def default_lock_path(repo: Path | None = None) -> Path:
    """Return the path of the C-more lock: ``pycmore-wt/.bob/cmore.lock`` next to the main
    checkout of the git repository at *repo*.

    *repo* is this file's repository if you leave it out. The path is the same for the main
    checkout and for each of its worktrees.
    """
    folder = repo if repo is not None else Path(__file__).resolve().parent
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=folder,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    main_checkout = Path(common).parent
    return main_checkout.parent / "pycmore-wt" / ".bob" / "cmore.lock"


_DELETE_LOCK = "If no run is under way, delete the file."


# How many runs may drive EA-PGM on this machine at the same time. A trial compared two runs with
# single ones. Nobody has tried three.
CMORE_LIMIT = 2
# What a run writes into ``cmore.lock`` while it holds a slot.
_SHARED_LINE = "cmore_desktop: cmore1.lock and cmore2.lock in this folder name the runs"
# How long a run waits while another one takes or frees a slot, in seconds. That takes milliseconds.
_SLOTS_TIMEOUT = 10.0
# How long a run tries to delete one of its lock files, in seconds. Windows does not delete a file
# that another process has open, such as a run that reads who holds the lock.
_DELETE_TIMEOUT = 2.0


def lock_slots(path: Path) -> list[Path]:
    """Return the lock file of each slot, ``cmore1.lock`` and ``cmore2.lock`` for ``cmore.lock``.

    There are ``CMORE_LIMIT`` slots.
    """
    return [path.with_name(f"{path.stem}{n}{path.suffix}") for n in range(1, CMORE_LIMIT + 1)]


def _read_line(path: Path) -> str | None:
    """Return the text of the lock file *path*, or None if it cannot be read."""
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


@contextmanager
def _slots_locked(path: Path) -> Generator[None]:
    """Keep other runs from taking or freeing a slot of the C-more lock *path*.

    It is a system lock on ``cmore.slots``. The system frees it if the process ends. The empty
    file stays, and does not mean that a run holds a slot.
    """
    file = path.with_suffix(".slots")
    fd = os.open(file, os.O_RDWR | os.O_CREAT)
    try:
        end = time.monotonic() + _SLOTS_TIMEOUT
        while not _try_lock(fd):
            if time.monotonic() >= end:
                raise TimeoutError(
                    f"Another run has kept {file} for {_SLOTS_TIMEOUT:.0f} s, so this run could not "
                    "take or free the C-more lock. Run it again later."
                )
            time.sleep(0.02)
        yield
    finally:
        os.close(fd)


def _holder(line: str | None) -> int | None:
    """Return the pid at the end of *line*, the text of a lock file, or None if it has none."""
    found = re.search(r"\(pid (\d+), [^()]*\)$", line or "")
    return None if found is None else int(found.group(1))


def _look(path: Path) -> tuple[str, str | None]:
    """Return a text that says who holds the lock file *path*, and the line in the file if that run
    has ended.

    The run has ended if the line names a pid, no process with that pid runs, and no process that
    the run started still runs.
    """
    line = _read_line(path)
    holder = "?" if line is None else line
    message = f"C-more is in use: the lock {path} exists and says {holder!r}."
    pid = _holder(line)
    if pid is None:
        return f"{message} Run again once that run has ended. {_DELETE_LOCK}", None
    if ended_runs.pid_runs(pid):
        return f"{message} A process with pid {pid} runs. Run again once that run has ended.", None
    try:
        left = ended_runs.left_by(pid)
    except OSError as error:
        return f"{message} Windows does not say whether that run has ended: {error}", None
    if left:
        return (
            f"{message} That run has ended, but a process that seems to come from it still runs "
            f"(pid {', '.join(map(str, left))}). Run again later."
        ), None
    return (
        f"{message} No process with pid {pid} runs. That run has ended without freeing the lock. "
        "Delete this file."
    ), line


def _delete_ended(path: Path, line: str) -> bool:
    """Delete the lock file *path*, which a run that has ended left with *line* in it.

    Print a line about it, and return whether Windows deleted the file.
    """
    try:
        _delete_if(path, line)
    except OSError:
        return False
    print(f"The run {line!r} has ended. Deleted its lock file {path}.", file=sys.stderr)
    return True


def _delete_if(path: Path, line: str) -> None:
    """Delete the lock file *path* if it holds *line*. Do nothing if the file does not exist.

    If another process has the file open, try again for ``_DELETE_TIMEOUT`` seconds.
    """
    end = time.monotonic() + _DELETE_TIMEOUT
    while True:
        try:
            if path.read_text(encoding="utf-8").strip() == line:
                path.unlink()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if time.monotonic() >= end:
                raise
        time.sleep(0.02)


class CmoreLock:
    """The lock that lets only ``CMORE_LIMIT`` runs drive EA-PGM on this machine at a time.

    It does not stop the user from running C-more.

    ``acquire`` creates the first file of ``lock_slots`` that does not exist, with a line that
    names *owner*. It raises LockHeldError, which names every holder, if all of them exist.
    ``release`` deletes the file, but only if it still holds that line. If Windows cannot delete
    it, ``release`` raises an OSError and ``held`` stays True, so you can call it again.

    With *alone*, ``acquire`` creates all the files, or raises LockHeldError if one exists. Use
    it for a run that has two EA-PGMs open, or that fails if another run starts one.

    With *micro*, ``acquire`` tries the last file first. Pass it for a run of EA1-PGM. Then the
    first slot is more often free for EA-PGM. Two runs of EA1-PGM may go on at the same time.
    ``micro_state.guard`` watches the same files and settings for both. If something there
    changes, each run that goes on at that moment fails.

    The file *path*, ``cmore.lock``, exists as long as a slot is taken. Older branches know only
    that file and refuse to start while it exists. A script can also create it by hand. If its
    text is not ``_SHARED_LINE``, its holder needs C-more alone, and ``acquire`` raises
    LockHeldError.

    If a run is killed, its files stay. If ``acquire`` needs a slot whose run has ended, it deletes
    the file, prints a line about that to stderr, and takes the slot. The file stays, and
    LockHeldError says why, in these cases:

    - The text of the file does not end with a pid.
    - A process with that pid runs. It can be another program that got the number later.
    - A process that the run started still runs. ``acquire`` does not end it.
    - Windows cannot delete the file, because another process has it open.
    """

    def __init__(self, path: Path, owner: str, *, alone: bool = False, micro: bool = False) -> None:
        self.path = path
        self.line = f"{owner} (pid {os.getpid()}, {datetime.now().isoformat(timespec='seconds')})"
        self._alone = alone
        self._micro = micro
        self._taken: list[Path] = []

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _slots_locked(self.path):
            try:
                refused = self._take()
            except BaseException:
                self._free()
                raise
            if refused:
                self._free()
                raise LockHeldError(" ".join(refused))

    def _take(self) -> list[str]:
        """Create the lock files that this run needs. Return a text about each holder that is in
        the way, or an empty list if the run has its files."""
        if not self._create(self.path, _SHARED_LINE) and _read_line(self.path) != _SHARED_LINE:
            return [_look(self.path)[0]]
        slots = lock_slots(self.path)
        if self._micro:
            slots.reverse()
        wanted = len(slots) if self._alone else 1
        refused = []
        for slot in slots:
            if not self._create(slot, self.line):
                message, ended = _look(slot)
                freed = ended is not None and _delete_ended(slot, ended)
                if not (freed and self._create(slot, self.line)):
                    refused.append(message)
                    continue
            self._taken.append(slot)
            if len(self._taken) == wanted:
                return []
        return refused

    def _create(self, path: Path, line: str) -> bool:
        """Create the lock file *path* with *line* in it, or return False if it exists."""
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        # If the line cannot be written, delete the file, so that no lock is left that no
        # run owns.
        try:
            file = os.fdopen(fd, "w", encoding="utf-8")
        except BaseException:
            os.close(fd)
            path.unlink(missing_ok=True)
            raise
        try:
            with file:
                file.write(line + "\n")
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return True

    def release(self) -> None:
        if self._taken:
            with _slots_locked(self.path):
                self._free()

    def _free(self) -> None:
        """Delete the files of this run, and ``cmore.lock`` if no slot is taken any more."""
        failed: OSError | None = None
        for path in list(self._taken):
            try:
                _delete_if(path, self.line)
                self._taken.remove(path)
            except OSError as exc:  # Go on, so that the other files do not stay too.
                failed = failed or exc
        if not any(slot.exists() for slot in lock_slots(self.path)):
            _delete_if(self.path, _SHARED_LINE)
        if failed is not None:
            raise failed

    @property
    def held(self) -> bool:
        """Whether this object has acquired the lock and not released it."""
        return bool(self._taken)

    @property
    def allows_micro(self) -> bool:
        """Whether the run that holds this lock may start EA1-PGM."""
        return self._alone or self._micro

    def __enter__(self) -> CmoreLock:
        self.acquire()
        return self

    def __exit__(self, kind: object, error: BaseException | None, trace: object) -> None:
        try:
            self.release()
        except OSError as exc:
            # An exception that already ends the with block matters more than the lock file.
            if error is None:
                raise
            error.add_note(f"The C-more lock {self.path} was not freed: {exc}")


# How long a run waits for its turn to start EA-PGM, in seconds. A run that converts a project
# with ``convert_ea9`` keeps its turn until the conversion ends.
_TURN_TIMEOUT = 300.0
# The longest that the Desktop Window Manager may take for one call before EA-PGM starts. On
# 2026-12-22 it took up to 0.5 s while the computer worked normally, and 1.6 s to 4 s around a
# start of C-more that slowed it down.
_SLOW_FRAME = 1.0
# How long a run keeps its turn while EA-PGM does not finish its start, in seconds.
_SHOWN_TIMEOUT = 60.0


class StartTimeoutError(RuntimeError):
    """Raised when a run may not start EA-PGM within ``_TURN_TIMEOUT`` seconds."""


def _try_lock(fd: int) -> bool:
    """Lock the open file *fd* for this process, or return False if another one has locked it.

    The system frees such a lock when the process ends, however it ends.
    """
    try:
        # ``os.name`` says which of the two modules Python has. The type checker knows only one.
        if os.name == "nt":
            msvcrt: Any = importlib.import_module("msvcrt")
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            fcntl: Any = importlib.import_module("fcntl")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):
        return False
    return True


def _frame_delay(timeout: float) -> float | None:
    """Return how many seconds the Desktop Window Manager takes for one call about a window.

    Return None if the call fails, or if it takes longer than *timeout* seconds. The window
    belongs to this process, and nobody sees it. On other systems than Windows, return 0.
    """
    if sys.platform != "win32":
        return 0.0
    user32, dwmapi = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        *[ctypes.c_int] * 4,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    dwmapi.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.c_void_p]
    dwmapi.DwmExtendFrameIntoClientArea.restype = ctypes.c_long
    took: list[float] = []

    def call() -> None:
        margins = (ctypes.c_int * 4)()
        window = user32.CreateWindowExW(
            0, "STATIC", "pycmore", WS_OVERLAPPEDWINDOW, 0, 0, 50, 50, None, None, None, None
        )
        if not window:
            return
        begin = time.monotonic()
        if dwmapi.DwmExtendFrameIntoClientArea(window, ctypes.byref(margins)) == 0:
            took.append(time.monotonic() - begin)
        user32.DestroyWindow(window)  # Only the thread that made a window can destroy it.

    # The call has no timeout of its own. A daemon thread does not keep Python from ending.
    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    end = time.monotonic() + timeout
    while thread.is_alive() and time.monotonic() < end:
        thread.join(0.1)
    return took[0] if took else None


class StartTurn:
    """The turn to start EA-PGM. Only one run on this machine has it at a time.

    ``acquire`` waits until no other run has the turn and the Desktop Window Manager
    (``dwm.exe``) answers quickly. It raises StartTimeoutError after ``_TURN_TIMEOUT`` seconds.
    The turn is a system lock on ``cmore.start``, next to the C-more lock *lock_path*. The
    system frees it if the process ends. The empty file stays, and does not mean that a run has
    the turn.

    ``cmore_session`` takes the turn itself. Code that starts EA-PGM in another way, such as
    with ``convert_ea9``, runs in ``with StartTurn(lock.path)``.
    """

    def __init__(self, lock_path: Path) -> None:
        self.path = lock_path.with_suffix(".start")
        self._fd: int | None = None

    def acquire(self) -> None:
        end = time.monotonic() + _TURN_TIMEOUT
        self._fd = os.open(self.path, os.O_RDWR | os.O_CREAT)
        try:
            while not _try_lock(self._fd):
                if time.monotonic() >= end:
                    raise StartTimeoutError(
                        f"Another run kept the turn to start C-more ({self.path}) for "
                        f"{_TURN_TIMEOUT:.0f} s. This run started nothing. Run it again later."
                    )
                time.sleep(0.25)
            while True:
                delay = _frame_delay(max(end - time.monotonic(), _SLOW_FRAME))
                if delay is not None and delay <= _SLOW_FRAME:
                    return
                if time.monotonic() >= end:
                    raise StartTimeoutError(
                        "The Desktop Window Manager of Windows (dwm.exe) did not answer within "
                        f"{_SLOW_FRAME:.0f} s, and this run tried for {_TURN_TIMEOUT:.0f} s. "
                        "C-more can hang at its start then, so this run started nothing. Leave "
                        "dwm.exe alone, and run again later."
                    )
                time.sleep(1.0)
        except BaseException:
            self.release()
            raise

    def release(self) -> None:
        """Give the turn back. After the first call, another call does nothing."""
        fd, self._fd = self._fd, None
        if fd is not None:
            os.close(fd)  # The system frees the lock with the file.

    def __enter__(self) -> StartTurn:
        self.acquire()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()


def _wait_started(desktop: Desktop, pid: int, editor: Editor) -> None:
    """Wait until EA-PGM shows its first dialog, or a main frame that the user could use.

    Return also if EA-PGM has ended, or after ``_SHOWN_TIMEOUT`` seconds. The code that drives
    the session then finds out what is wrong.
    """
    end = time.monotonic() + _SHOWN_TIMEOUT
    while time.monotonic() < end and desktop.alive(pid):
        for window in desktop.windows(pid):
            if window.title.startswith(editor.start_dialog):
                return
            if window.enabled and is_main(window, editor):
                return
        time.sleep(0.25)


@contextmanager
def cmore_session(
    owner: str,
    *,
    lock_path: Path | None = None,
    exe: Path | None = None,
    editor: Editor = CM5,
    desktop_factory: Callable[[], Desktop] | None = None,
    held: CmoreLock | None = None,
) -> Generator[tuple[Desktop, int]]:
    """Take the C-more lock, launch *editor* on a hidden desktop, and yield the desktop and pid.

    It runs the session through ``_hidden.hidden_session``. See that function for *exe*, the
    temp folder and how EA-PGM ends. *desktop_factory* is ``Win32Desktop`` if you leave it out.

    *owner* is the text that the lock file shows to other runs. When the ``with`` block ends,
    also by an exception, the session ends every process that it launched and then frees the
    lock. If Windows cannot end a process, the exception names its pid, and the lock is freed
    all the same. It raises LockHeldError if other runs hold every slot of the lock, and nothing
    starts.

    A ``cmore_network.Watch`` looks at the network connections during the session. If C-more
    connects to another computer that the user did not allow, or if the watch cannot do its work, the
    session ends C-more and raises PanelNotAllowedError. If EA-PGM 9.03 or 6.80 has saved the address of such
    a panel, or if the list of allowed panels cannot be read, nothing starts.

    Before anything else, the session deletes the temp folders of sessions whose run was killed.
    ``ended_runs.remove_temp_folders`` says which ones.

    Only one run at a time starts EA-PGM. The session waits for its ``StartTurn``, and gives it
    back once EA-PGM shows its first dialog. If the turn does not come in time, it raises
    StartTimeoutError, and nothing starts.

    Pass *held* to run more than one session under one lock. *held* is a ``CmoreLock`` that
    the caller has acquired. The session then neither takes the lock nor frees it, and
    *owner* and *lock_path* are not used.
    """
    factory = desktop_factory if desktop_factory is not None else Win32Desktop
    if held is not None:
        if not held.held:
            raise ValueError("cmore_session: the lock passed as held is not acquired.")
        if editor == MICRO and not held.allows_micro:
            raise ValueError("cmore_session: EA1-PGM needs a CmoreLock with micro=True.")
        path = held.path
        lock: AbstractContextManager[object] = nullcontext()
    else:
        path = lock_path if lock_path is not None else default_lock_path()
        lock = CmoreLock(path, owner, micro=editor == MICRO)
    turn = StartTurn(path)
    watch = cmore_network.Watch(path.parent)

    def watched() -> Desktop:
        desktop = factory()
        desktop.watch = watch
        return desktop

    ended_runs.remove_temp_folders()
    session = _hidden.hidden_session(watched, exe=exe, editor=editor)
    try:
        with lock, turn, closing(session), session as started:
            _wait_started(*started, editor)
            turn.release()
            yield started
            started[0].check_processes()
    except Exception as exc:
        # The error that the caller got says only that EA-PGM ended. The watch knows why.
        watch.stop()
        watch.check(exc)
        raise
    finally:
        watch.stop()
    watch.check()


def wait_window(
    desktop: Desktop,
    pid: int,
    match: Callable[[Window], bool],
    timeout: float = 30.0,
    poll: float = 0.25,
) -> Window:
    """Return the first visible top-level window of *pid* for which *match* returns True.

    Raise TimeoutError, with the titles of the windows that *pid* shows, if none matches
    within *timeout* seconds.
    """
    end = time.monotonic() + timeout
    while True:
        windows = desktop.windows(pid)
        for window in windows:
            if match(window):
                return window
        if time.monotonic() >= end:
            shown = [(w.cls, w.title) for w in windows]
            raise TimeoutError(f"No matching window after {timeout} s. Windows of {pid}: {shown}")
        time.sleep(poll)


def dump(desktop: Desktop, pid: int, folder: Path, label: str) -> Path:
    """Write every visible window of *pid* and its controls to ``<label>.json`` in *folder*.

    Save a PNG of each window next to it. Return the path of the JSON file.
    """
    folder.mkdir(parents=True, exist_ok=True)
    found: list[dict[str, Any]] = []
    for window in desktop.windows(pid):
        shot = folder / f"{label}_{window.hwnd:x}.png"
        record = asdict(window)
        record["png"] = shot.name if desktop.screenshot(window.hwnd, shot) else None
        record["controls"] = [asdict(control) for control in desktop.controls(window.hwnd)]
        found.append(record)
    path = folder / f"{label}.json"
    path.write_text(json.dumps({"pid": pid, "windows": found}, indent=1), encoding="utf-8")
    return path


CB_GETCOUNT = 0x0146
CB_GETCURSEL = 0x0147
CB_GETLBTEXT = 0x0148
CB_GETLBTEXTLEN = 0x0149
CB_SETCURSEL = 0x014E
LB_SETSEL = 0x0185
LB_SETCURSEL = 0x0186
LB_GETSEL = 0x0187
LB_GETCURSEL = 0x0188
LB_GETTEXT = 0x0189
LB_GETTEXTLEN = 0x018A
LB_GETCOUNT = 0x018B
GWL_STYLE = -16
LBS_MULTIPLESEL, LBS_EXTENDEDSEL = 0x0008, 0x0800
LVM_GETITEMCOUNT = 0x1004
LVM_GETNEXTITEM = 0x100C
LVM_GETSELECTEDCOUNT = 0x1032
LVNI_SELECTED = 0x0002
WM_KEYDOWN = 0x0100
VK_HOME = 0x24
VK_DOWN = 0x28
WS_OVERLAPPEDWINDOW = 0x00CF0000
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1


def is_error(result: int) -> bool:
    """Return whether *result*, a message's answer, is -1 (CB_ERR, LB_ERR).

    SendMessageTimeoutW returns the answer as an unsigned number. A 32-bit control's -1 can
    arrive as 0xFFFFFFFF or as 0xFFFFFFFFFFFFFFFF, so only the low 32 bits count.
    """
    return result & 0xFFFFFFFF == 0xFFFFFFFF


TOKEN_QUERY = 0x0008
TOKEN_ADJUST_DEFAULT = 0x0080
TOKEN_VIRTUALIZATION_ENABLED = 24


def _redirects(process: int, on: bool | None = None) -> bool:
    """Return whether Windows redirects what the process with the handle *process* writes in
    program folders to the user's ``VirtualStore`` folder. If *on* is given, set that first.

    Raise DesktopError if Windows does not answer. The caller checks that a change worked.
    """
    if sys.platform != "win32":
        raise DesktopError("Only Windows redirects files.")
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.SetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
        process, TOKEN_QUERY | TOKEN_ADJUST_DEFAULT, ctypes.byref(token)
    ):
        raise DesktopError(f"OpenProcessToken failed: {ctypes.WinError(ctypes.get_last_error())}")
    try:
        value, length = wintypes.DWORD(bool(on)), wintypes.DWORD()
        size = ctypes.sizeof(value)
        if on is not None:
            advapi32.SetTokenInformation(
                token, TOKEN_VIRTUALIZATION_ENABLED, ctypes.byref(value), size
            )
        read = advapi32.GetTokenInformation(
            token, TOKEN_VIRTUALIZATION_ENABLED, ctypes.byref(value), size, ctypes.byref(length)
        )
        if not read:
            error = ctypes.WinError(ctypes.get_last_error())
            raise DesktopError(f"GetTokenInformation failed: {error}")
        return bool(value.value)
    finally:
        kernel32.CloseHandle(token)


def _stop_redirection(process: int) -> None:
    """Turn the redirection of ``_redirects`` off for the process with the handle *process*.

    Raise DesktopError if it is still on.
    """
    if _redirects(process, on=False):
        raise DesktopError("Windows still redirects the files of the process.")


class _JobAccounting(ctypes.Structure):
    """JOBOBJECT_BASIC_ACCOUNTING_INFORMATION."""

    _fields_ = [
        ("times", ctypes.c_int64 * 4),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


class Win32Desktop(_hidden.Win32Desktop, Desktop):
    """The real desktop, with the runner's commands, combo boxes, lists and crash records."""

    # The program of each process in the job.
    _programs: dict[int, str] = {}
    # Whether `without_boxes` is active.
    _hides_boxes = False

    @contextmanager
    def without_boxes(self) -> Generator[None]:
        """Read no text of a box that a user can type into, and take no picture, during the ``with`` block.

        For a dialog that shows a password. A dump of its windows then has no password either.
        """
        self._hides_boxes = True
        try:
            yield
        finally:
            self._hides_boxes = False

    def _read_text(self, hwnd: int) -> str | None:
        # The class is Edit, or TEdit in EA1-PGM.
        if self._hides_boxes and "edit" in self._class_name(hwnd).casefold():
            return ""
        return super()._read_text(hwnd)

    def screenshot(self, hwnd: int, path: Path) -> bool:
        return not self._hides_boxes and super().screenshot(hwnd, path)

    def cmore_processes(self) -> list[int]:
        names = self._process_names()
        return [pid for pid, name in names.items() if name.casefold() in PROGRAMS]

    def program_path(self, pid: int) -> Path | None:
        kernel32 = self._api.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            size = wintypes.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            query = kernel32.QueryFullProcessImageNameW
            query.argtypes = [
                wintypes.HANDLE,
                wintypes.DWORD,
                wintypes.LPWSTR,
                ctypes.POINTER(wintypes.DWORD),
            ]
            return Path(buffer.value) if query(handle, 0, buffer, ctypes.byref(size)) else None
        finally:
            kernel32.CloseHandle(handle)

    def saved_panels(self, exe: Path) -> dict[str, str]:
        version = self.file_version(exe)
        return {} if version is None else cmore_network.saved_panels(version)

    def neighbors(self) -> dict[str, str]:
        return ea9_neighbor.neighbors()

    def connections(self) -> set[cmore_network.Connection]:
        try:
            pids = self._job_pids()
        except OSError:
            if self._closed:  # ``shutdown`` closed the job while the watch looked.
                return set()
            raise
        # Read a name while its process runs. Windows does not list a process that has ended, but
        # its connection can still be in the table.
        known = self._programs
        if not pids <= known.keys():
            known = known | self._process_names()
        self._programs = {pid: known[pid] for pid in pids if pid in known}
        found = cmore_network.remote_addresses(pids)
        return {(self._programs.get(pid, ""), address) for pid, address in found}

    def _prepare_process(self, handle: int) -> None:
        # The process is in the job and has not run yet. If the watch finds a problem after this
        # check, it ends the job, and with it this process.
        if self.watch is None:
            raise DesktopError("The runner starts C-more only with a watch over its connections.")
        self.watch.check()
        if self.editor == MICRO:
            _stop_redirection(handle)

    def _child_processes(self) -> tuple[dict[int, str], int]:
        if self._job is None:
            return {}, 0
        pids = self._job_pids() - self._launched
        info = _JobAccounting()
        if not self._api.kernel32.QueryInformationJobObject(
            self._job,
            JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        ):
            raise self._api.error()
        names = self._process_names() if pids else {}
        found = {pid: names.get(pid, "a process without a name") for pid in pids}
        return found, info.TotalProcesses - len(self._launched)

    @_on_desktop_thread
    def _select(self, hwnd: int, index: int, notification: int) -> bool:
        selected = self._send(hwnd, CB_SETCURSEL, index)
        if selected is None or is_error(selected):
            return False
        # WinForms runs a ComboBox's SelectedIndexChanged when its parent reflects this
        # notification back to the box. CB_SETCURSEL alone sends no notification.
        return self._notify(hwnd, notification)

    def _notify(self, hwnd: int, notification: int) -> bool:
        """Send the parent of *hwnd* its notification, and return whether the parent answered."""
        u = self._api.user32
        parent = u.GetParent(hwnd)
        if not parent:
            return False
        wparam = (notification << 16) | (u.GetDlgCtrlID(hwnd) & 0xFFFF)
        return self._send(parent, WM_COMMAND, wparam, hwnd) is not None

    @_on_desktop_thread
    def _select_in_list(self, hwnd: int, index: int) -> bool:
        style = self._api.user32.GetWindowLongW(hwnd, GWL_STYLE)
        # A list with several selections refuses LB_SETCURSEL, and a list with one refuses
        # LB_SETSEL.
        if style & (LBS_MULTIPLESEL | LBS_EXTENDEDSEL):
            selected = self._send(hwnd, LB_SETSEL, 1, index)
        else:
            selected = self._send(hwnd, LB_SETCURSEL, index)
        if selected is None or is_error(selected):
            return False
        return self._notify(hwnd, LBN_SELCHANGE)

    @_on_desktop_thread
    def _list_selected(self, hwnd: int, index: int) -> bool:
        state = self._send(hwnd, LB_GETSEL, index)
        return state is not None and not is_error(state) and state > 0

    def crashes(self, pid: int, since: datetime) -> list[Crash]:
        return [
            crash
            for crash in application_crashes(since)
            if crash.pid == pid and crash.app.casefold() in PROGRAMS
        ]

    def _items(
        self, hwnd: int, count: int, length: int, get: int, current: int
    ) -> tuple[list[str], int] | None:
        total = self._send(hwnd, count)
        if total is None or is_error(total):
            return None
        items: list[str] = []
        for index in range(total):
            size = self._send(hwnd, length, index)
            if size is None or is_error(size):
                return None
            buffer = ctypes.create_unicode_buffer(size + 1)
            if self._send(hwnd, get, index, ctypes.addressof(buffer)) is None:
                return None
            items.append(buffer.value)
        selected = self._send(hwnd, current)
        if selected is None:
            return None
        return items, -1 if is_error(selected) else selected

    @_on_desktop_thread
    def _combo_box(self, hwnd: int) -> tuple[list[str], int] | None:
        return self._items(hwnd, CB_GETCOUNT, CB_GETLBTEXTLEN, CB_GETLBTEXT, CB_GETCURSEL)

    @_on_desktop_thread
    def _list_box(self, hwnd: int) -> tuple[list[str], int] | None:
        return self._items(hwnd, LB_GETCOUNT, LB_GETTEXTLEN, LB_GETTEXT, LB_GETCURSEL)

    @_on_desktop_thread
    def _list_view_count(self, hwnd: int) -> int | None:
        return self._send(hwnd, LVM_GETITEMCOUNT)

    @_on_desktop_thread
    def _select_row(self, hwnd: int, index: int) -> None:
        for key in (VK_HOME, *[VK_DOWN] * index):
            self._send(hwnd, WM_KEYDOWN, key)

    @_on_desktop_thread
    def _selected_rows(self, hwnd: int) -> tuple[int, int] | None:
        count = self._send(hwnd, LVM_GETSELECTEDCOUNT)
        first = self._send(hwnd, LVM_GETNEXTITEM, -1, LVNI_SELECTED)
        if count is None or first is None:
            return None
        return count, -1 if is_error(first) else first
