"""Copy a C-more Micro project for a run of EA1-PGM, and check the folder that it stores.

The last text in the first section of an ``.mgp`` file is a folder. EA1-PGM writes its own
``Project`` folder there when it makes a project. Nobody has tested what it does with the
folder, and it may write backups there. So ``copy_project`` accepts only a project whose
folder is in the program folder or in the run's own folder.
"""

from __future__ import annotations

import ntpath
import shutil
import struct
from pathlib import Path

from micro_state import PROGRAM

from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9._fonts import _read_list
from pycmore.ea9._records import _Cursor, _encode_text

SAMPLES = PROGRAM / "Project"
# The folder that EA1-PGM stores in a project that it makes. The tests also run on Linux.
NEUTRAL = ntpath.join(str(PROGRAM), "Project", "")
# After the fonts, the screen numbers and the protocols come 96 bytes, and then the folder.
_BEFORE_FOLDER = 96


class FolderRefusedError(RuntimeError):
    """Raised for a project whose stored folder EA1-PGM must not get."""


def _folder_at(section: bytes) -> tuple[int, str]:
    """Return the offset of the folder in the first section, and the folder."""
    _, at = _read_list(section)
    cursor = _Cursor(section, at)
    for _ in range(2):  # The screen numbers and the protocols.
        cursor.take(2 * cursor.number("<H"))
    cursor.take(_BEFORE_FOLDER)
    at = cursor.pos
    folder = cursor.text()
    if cursor.pos != len(section):
        raise cursor.error("the first section goes on after the folder.")
    return at, folder


def stored_folder(data: bytes) -> str:
    """Return the folder that the ``.mgp`` file *data* stores, or "" if it stores none.

    It does not check the checksum, so it also reads a file that EA1-PGM refuses. Raise
    ValueError if the folder is not where it should be.
    """
    if len(data) < 8:
        raise ValueError("The file is too short for its header.")
    start, size = struct.unpack_from("<II", data)
    return _folder_at(data[start : start + size])[1]


def with_folder(section: bytes, folder: str = NEUTRAL) -> bytes:
    """Return the first *section* of a project with *folder* as its stored folder."""
    at, _ = _folder_at(section)
    return section[:at] + _encode_text(folder)


def _inside(folder: str, root: str) -> bool:
    folder, root = (ntpath.normcase(ntpath.normpath(p)) for p in (folder, root))
    return folder == root or folder.startswith(root.rstrip("\\") + "\\")


def check_folder(data: bytes, out: Path) -> str:
    """Return the folder that the project *data* stores.

    Raise FolderRefusedError if the folder is not in the program folder and not in *out*, or if
    the project stores none.
    """
    try:
        folder = stored_folder(data)
    except ValueError as exc:
        raise FolderRefusedError(
            f"The runner cannot read the folder that the project stores: {exc}"
        ) from exc
    if not any(_inside(folder, str(root)) for root in (PROGRAM, out)):
        raise FolderRefusedError(
            f"The project stores the folder {folder!r}, and EA1-PGM could write there. The "
            "runner opens only a project whose folder is in EA1-PGM's program folder or in --out."
        )
    return folder


def is_sample(data: bytes) -> bool:
    """Return whether *data* is the same as a project that EA1-PGM installed."""
    return any(data == path.read_bytes() for path in SAMPLES.glob("*.mgp"))


def copy_project(project: Path, copy: Path, out: Path) -> str:
    """Copy *project* to *copy*, and return the folder that the copy stores.

    The copy is byte for byte the same, unless *project* is an installed sample whose folder
    ``check_folder`` refuses. The copy of such a sample stores ``NEUTRAL``. Raise
    FolderRefusedError for any other project that ``check_folder`` refuses, and make no copy.
    """
    data = project.read_bytes()
    try:
        folder = check_folder(data, out)
    except FolderRefusedError:
        if not is_sample(data):
            raise
        container = parse_container(data, MICRO)
        first, *others = container.sections
        assert first is not None  # parse_container checked it.
        sections = (with_folder(first), *others)
        copy.write_bytes(format_container(type(container)(sections, container.screens), MICRO))
        return check_folder(copy.read_bytes(), out)
    shutil.copyfile(project, copy)
    return folder
