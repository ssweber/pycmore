"""Keep a hidden C-more from contacting a panel that the user did not allow.

EA-PGM 9.03 can connect to a panel when it starts, before it opens a project. A run in December
2026 saw a connection to the address that C-more had saved for the user's panel. So
``cmore_session`` uses this module in two ways:

- Before EA-PGM 9.03 starts, ``check_saved`` compares the saved addresses with those that the user
  allowed. It only reads the registry. It does the same before an EA-PGM 6.80 starts that runs from a
  copy of its program folder, because only that one starts a simulator.
- While a session runs, a ``Watch`` looks at the TCP connections of every process in the job. If
  one goes to another computer that is not allowed, it ends those processes. It also ends them if
  it cannot do its work.

The user allowed only the connection that C-more itself opens when it starts. So a simulator, such as
``EA-Run.exe``, may not connect to any other computer, also not to an allowed panel.

The user allows an address with a line in ``allowed-panels.txt``, in the folder of the C-more lock
and outside the repository. No message of this module names an address, because messages go into
``result.json``. The watch writes the address that it found into ``refused-address.txt`` in the
same folder.

The watch looks every ``_POLL`` seconds, so it can miss a connection that ends sooner. It does not
see UDP, because Windows does not record where a process sends UDP packets.
"""

from __future__ import annotations

import ctypes
import ipaddress
import struct
import sys
import threading
from collections.abc import Callable, Iterable
from contextlib import suppress
from datetime import datetime
from pathlib import Path

ALLOWED_FILE = "allowed-panels.txt"
REFUSED_FILE = "refused-address.txt"
_POLL = 0.1
# How long ``Watch.stop`` waits for the thread of the watch.
_STOP_TIMEOUT = 30.0

Connection = tuple[str, str]
"""The program of a process, or "" if its name is not known, and the address of the other computer."""
_NO_PANEL = {"ea-run.exe", "ea3_t4cl.exe", "ea3_t6cl.exe", "panel.exe", ""}
"""The programs that may not contact even an allowed panel."""

_AF_INET, _AF_INET6 = 2, 23
_TCP_TABLE_OWNER_PID_ALL = 5
_ERROR_INSUFFICIENT_BUFFER = 122
# The format of a row in network byte order, except for the pid and the state, which are not.
_ROW_4 = struct.Struct("=I4sI4sII")  # State, local address, port, remote address, port, pid.
_ROW_6 = struct.Struct("=16sII16sIIII")  # Local address, scope, port, remote ones, state, pid.


class PanelNotAllowedError(RuntimeError):
    """Raised when C-more has saved, or contacts, an address that the user did not allow."""


class AllowFileError(RuntimeError):
    """Raised when ``allowed-panels.txt`` exists and cannot be read as text."""


def allowed_addresses(folder: Path) -> frozenset[str]:
    """Return the addresses in ``allowed-panels.txt`` in *folder*: one on each line.

    A line that starts with ``#`` is a comment. Without the file, no address is allowed. Raise
    AllowFileError if the file is not UTF-8 text or cannot be read.
    """
    path = folder / ALLOWED_FILE
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return frozenset()
    except OSError as exc:
        raise AllowFileError(f"The runner could not read {path}: {exc.strerror}.") from exc
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:  # Text in UTF-16. The error has no cause, because that would show the text.
        raise AllowFileError(
            f"{path} is not UTF-8 text, so nothing started. Write it again as UTF-8, with one "
            "address on each line. In Windows PowerShell, use Set-Content -Encoding utf8, because "
            "> writes UTF-16."
        ) from None
    lines = (line.strip() for line in text.splitlines())
    return frozenset(_plain(line) for line in lines if line and not line.startswith("#"))


def _plain(address: str) -> str:
    """Return *address* in its usual form, an IPv4 address inside an IPv6 one as IPv4.

    Return any other text, such as the name of a computer, as it is.
    """
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return address
    return str(getattr(found, "ipv4_mapped", None) or found)


def saved_panels(version: tuple[int, ...]) -> dict[str, str]:
    """Return what EA-PGM of the file version *version* has saved for each panel.

    The keys are the names of the registry values. In 9.03, a name is such as ``Info_1``, and the value is a
    text with commas, such as ``33633,1,192.0.2.7,,9999,1``. In 6.80, a name is such as
    ``Ethernet IPAddress 1``, and the value is the address.
    """
    if sys.platform != "win32":
        return {}
    import winreg

    program = f"EA-PGM {'.'.join(map(str, version))}"
    found: dict[str, str] = {}
    for folder, start in (("ConnectionInfo", "Info_"), ("Connection", "Ethernet IPAddress")):
        key = rf"Software\WinSystem\{program}\{folder}"
        try:
            handle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            continue
        with handle:
            values = [winreg.EnumValue(handle, i) for i in range(winreg.QueryInfoKey(handle)[1])]
        found |= {name: str(value) for name, value, _ in values if name.startswith(start)}
    return found


def check_saved(saved: dict[str, str], allowed: frozenset[str], folder: Path) -> None:
    """Raise PanelNotAllowedError if *saved* has an address that is not in *allowed*.

    *saved* is what ``saved_panels`` returned, and *allowed* what ``allowed_addresses`` returned for
    *folder*. Only one form of the text is known. So each part that is not a whole number counts as
    an address, such as the name of a computer.
    """
    for name, text in saved.items():
        parts = [part.strip() for part in text.split(",")]
        if any(part and not part.isdecimal() and _plain(part) not in allowed for part in parts):
            raise PanelNotAllowedError(
                f"C-more has saved a panel ({name}) that this computer does not allow for hidden "
                "runs. C-more can connect to it when it starts, so nothing started. Ask the user. "
                f"If hidden runs may contact that panel, the user adds its address to "
                f"{folder / ALLOWED_FILE}."
            )


def is_elsewhere(local: str, remote: str) -> bool:
    """Return whether a connection from the address *local* to *remote* leaves this computer."""
    address = ipaddress.ip_address(_plain(remote))
    return not (address.is_loopback or address.is_unspecified or remote == local)


def _table(family: int) -> bytes:
    """Return the TCP table of Windows for the address family *family*, as it is in memory."""
    if sys.platform != "win32":
        return bytes(4)
    call = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
    size = ctypes.c_ulong(0)
    buffer = ctypes.create_string_buffer(4)
    # The table can grow between the call that asks for its size and the next one.
    for _ in range(10):
        result = call(buffer, ctypes.byref(size), False, family, _TCP_TABLE_OWNER_PID_ALL, 0)
        if result == 0:
            return buffer.raw
        if result != _ERROR_INSUFFICIENT_BUFFER:
            break
        buffer = ctypes.create_string_buffer(size.value + 1024)
        size.value = len(buffer)
    raise OSError(f"GetExtendedTcpTable failed with the code {result}.")


def remote_addresses(pids: Iterable[int]) -> set[tuple[int, str]]:
    """Return the pid and the address of the other computer for each TCP connection that a process
    of *pids* has, or tries to open."""
    wanted, found = set(pids), set()
    for family, row in ((_AF_INET, _ROW_4), (_AF_INET6, _ROW_6)):
        data = _table(family)
        (count,) = struct.unpack_from("=I", data)
        for index in range(count):
            fields = row.unpack_from(data, 4 + index * row.size)
            local, remote = (fields[1], fields[3]) if family == _AF_INET else (fields[0], fields[3])
            texts = [str(ipaddress.ip_address(part)) for part in (local, remote)]
            if fields[-1] in wanted and is_elsewhere(*texts):
                found.add((fields[-1], _plain(texts[1])))
    return found


def _reason(exc: Exception) -> str:
    """Return the text of an OSError, or only the type of another error, whose text could name
    an address."""
    return str(exc) if isinstance(exc, OSError) else type(exc).__name__


class Watch:
    """Looks at the connections of a session, and ends its processes if one is not allowed.

    A session must not run without its watch. So whatever stops the watch, other than ``stop``, also
    ends the processes, and ``check`` then raises the reason.
    """

    def __init__(self, folder: Path) -> None:
        self.problem = ""
        self.folder = folder
        self._ended = False
        self._refused: list[Connection] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(
        self,
        allowed: frozenset[str],
        connections: Callable[[], set[Connection]],
        end: Callable[[], bool],
    ) -> None:
        """Look one time, and then again and again on a thread of its own.

        *allowed* is what ``allowed_addresses`` returned. *connections* returns the connections of
        the processes to other computers. *end* ends the processes and returns whether all have
        ended. Raise PanelNotAllowedError if the first look finds a problem. Call it before the
        processes start.
        """
        self._look(allowed, connections)
        self._write_refused()
        self.check()
        thread = threading.Thread(target=self._run, args=(allowed, connections, end), daemon=True)
        thread.start()
        self._thread = thread

    def _run(
        self,
        allowed: frozenset[str],
        connections: Callable[[], set[Connection]],
        end: Callable[[], bool],
    ) -> None:
        try:
            while not self.problem and not self._stop.wait(_POLL):
                self._look(allowed, connections)
        except BaseException as exc:  # Nothing may end the watch without a problem.
            self.problem = (
                f"The watch over the connections of C-more stopped: {type(exc).__name__}."
            )
        pause, last = 0.0, False
        while self.problem and not self._ended and not last:
            last = self._stop.wait(pause)  # After ``stop``, try one more time.
            with suppress(BaseException):
                self._ended = end()
            pause = _POLL
        # C-more stays connected until it has ended, so this comes last.
        self._write_refused()

    def _look(self, allowed: frozenset[str], connections: Callable[[], set[Connection]]) -> None:
        """Set ``problem`` if a connection is not allowed, or if this look fails."""
        try:
            refused = {
                (program, address)
                for program, address in connections()
                if address not in allowed or program.casefold() in _NO_PANEL
            }
        except Exception as exc:
            self.problem = f"The runner could not read the connections of C-more ({_reason(exc)})."
            return
        if refused:
            self._refused = sorted(refused)
            self.problem = (
                f"{', '.join(sorted({program or 'A process' for program, _ in refused}))} "
                "connected to another computer, and hidden runs do not allow this connection. "
                f"The address is in {self.folder / REFUSED_FILE}."
            )

    def _write_refused(self) -> None:
        """Write the connections that ended the session into ``refused-address.txt``."""
        if not self._refused:
            return
        line = f"{datetime.now().isoformat(timespec='seconds')} {self._refused}\n"
        try:
            (self.folder / REFUSED_FILE).write_text(line, encoding="utf-8")
        except Exception as exc:
            self.problem += f" The runner could not write that file ({_reason(exc)})."

    def stop(self) -> None:
        """End the watch. Call it after the session has ended its processes.

        If the thread does not stop within ``_STOP_TIMEOUT``, that is a problem for ``check``.
        """
        if self._thread is None or self._stop.is_set():
            return
        self._stop.set()
        self._thread.join(_STOP_TIMEOUT)
        if self._thread.is_alive():
            hangs = "The watch over the connections of C-more hangs in a call to Windows."
            self.problem = f"{self.problem} {hangs}".lstrip()

    def check(self, cause: BaseException | None = None) -> None:
        """Raise PanelNotAllowedError if the watch found a problem.

        *cause* is the error that ended the session. The message has its text if C-more may
        still run, with its notes, because one of them names the pid.
        """
        if not self.problem:
            return
        if self._thread is None:
            end = "Nothing started."
        elif self._ended:
            end = "The runner ended C-more."
        else:
            told = [] if cause is None or isinstance(cause, PanelNotAllowedError) else [str(cause)]
            end = " ".join(["C-more may still run.", *told, *getattr(cause, "__notes__", ())])
        raise PanelNotAllowedError(f"{self.problem} {end}") from cause
