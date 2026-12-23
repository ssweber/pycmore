"""Print the settings of the object types of the installed C-more Micro 4.51.

    uv run python devtools/micro_bindings.py [TYPE ...]

TYPE is the name of a type in an `.mgp` file without ``Tx``, such as `PushButton`. Without one, the
script prints each type that `pycmore.ea9._micro` has. It loads `EATx<TYPE>.dll` in the 32-bit
PowerShell, as `ea9_bindings.py` does for EA9. It starts no EA1-PGM and changes no file.

The output has the ID of each setting and its name, if pycmore knows it. A DLL of C-more Micro marks an
array with bit 11 of the ID. The script prints such an ID as pycmore writes it, with bit 15. Copy the IDs
of another type into `TYPES` in `src/pycmore/ea9/_micro.py`.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ea9_bindings import read_ids  # noqa: E402
from micro_state import PROGRAM  # noqa: E402

from pycmore.ea9._container import MICRO  # noqa: E402
from pycmore.ea9._micro import TYPES  # noqa: E402
from pycmore.ea9._records import _from_file  # noqa: E402
from pycmore.ea9._schema import SETTING_NAMES  # noqa: E402
from pycmore.ea9.kinds import CLASSES  # noqa: E402

EXE = PROGRAM / "EA1-PGM.exe"


def micro_dll(name: str) -> Path:
    """Return the path of the DLL of the type *name*."""
    return PROGRAM / f"EATx{name}.dll"


def micro_ids(name: str) -> list[int] | str:
    """Return the IDs of the settings of the type *name* as pycmore writes them, or why there are none."""
    found = read_ids(micro_dll(name))
    return found if isinstance(found, str) else [_from_file(key, MICRO) for key in found]


def micro_names() -> dict[int, str]:
    """Return the name of each setting in EA1-PGM.exe, by the ID as pycmore writes it.

    The program has them in a table. A row is an ID and the address of a name, with four bytes each. The
    first row is 0x3001, "Contrast", and a row without a name ends the table.

    Raises:
        ValueError: The program has no such table.
    """
    data = EXE.read_bytes()
    head = struct.unpack_from("<I", data, 0x3C)[0]
    count, length = struct.unpack_from("<H12xH", data, head + 6)
    base = struct.unpack_from("<I", data, head + 52)[0]
    # The address, the size in the file and the place in the file of each section.
    sections = [
        struct.unpack_from("<12x3I", data, head + 24 + length + 40 * n) for n in range(count)
    ]

    def name(pointer: int) -> str:
        for address, size, place in sections:
            if 0 <= (offset := pointer - base - address) < size:
                text = data[place + offset : place + offset + 200].decode("utf-16-le", "replace")
                return text.partition("\0")[0]
        return ""

    at = data.find(struct.pack("<I", 0x3001))
    while at >= 0 and name(struct.unpack_from("<I", data, at + 4)[0]) != "Contrast":
        at = data.find(struct.pack("<I", 0x3001), at + 1)
    if at < 0:
        raise ValueError(f"{EXE} has no table with the names of the settings.")
    found = {}
    while text := name(struct.unpack_from("<I", data, at + 4)[0]):
        found[_from_file(struct.unpack_from("<I", data, at)[0], MICRO)] = text
        at += 8
    return found


def main(argv: list[str] | None = None) -> int:
    names = sys.argv[1:] if argv is None else argv
    known = {prop.id: prop.path for cls in CLASSES.values() for prop in cls.SETTINGS}
    failed = False
    for name in names or [kind.name for kind in TYPES.values()]:
        found = micro_ids(name)
        if isinstance(found, str):
            print(f"{name}: {found}", file=sys.stderr)
            failed = True
            continue
        print(name)
        for key in sorted(found, key=lambda key: key & 0xFFF):
            print(f"    {key:#06x} {SETTING_NAMES.get(key) or known.get(key, '')}".rstrip())
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
