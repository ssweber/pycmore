"""Read and write the recipe sheets of an `.eap9` file.

A section of the file holds the file name and the contents of each sheet. The contents are those of the
``.csv`` file that C-more keeps for the sheet: a text in UTF-16 with a tab between two cells.
"""

from __future__ import annotations

from collections.abc import Mapping

SHEETS = 8  # The number of the section in the container.


def format_sheets(sheets: Mapping[str, str]) -> bytes:
    """Return the section for *sheets*, which maps the name of each sheet to its text."""
    parts = [len(sheets).to_bytes(2, "little")]
    for name, text in sheets.items():
        file, data = f"{name}.csv".encode("utf-16-le"), f"\ufeff{text}".encode("utf-16-le")
        parts += [bytes([len(file) + 1]), file, b"\0", len(data).to_bytes(4, "little"), data]
    return b"".join(parts)


def parse_sheets(section: bytes) -> dict[str, str]:
    """Return the text of each sheet in *section*, or raise ValueError if it has another layout."""
    at, sheets = 2, {}
    for _ in range(int.from_bytes(section[:2], "little")):
        name = at + 1 + int.from_bytes(section[at : at + 1])
        data = name + 4
        end = data + int.from_bytes(section[name:data], "little")
        file = section[at + 1 : name - 1].decode("utf-16-le")
        sheets[file.removesuffix(".csv")] = section[data:end].decode("utf-16")
        at = end
    if at != len(section):
        raise ValueError("its recipe sheets have another layout.")
    return sheets
