"""Build the Q5 Message Database import files from rows written in this script.

Run from the repo root: uv run python tests/fixtures/cmore/v9.03/go-no-go/q5_make_imports.py

The script writes two files beside it with pycmore._xls.write_xls. Both hold the same three
messages, 20, 21 and 22, which the fixture project does not have. No row comes from a fixture.

- q5_messages_numbers.xls: MsgID, the colors, TextSize and SoundRepeat are number cells. The
  four flags are boolean cells. C-more's own export uses these cell types.
- q5_messages_text.xls: every value is a text cell. A number is written in decimal digits, and
  a flag is `True` or `False`, as in the Event Manager export.
"""

from pathlib import Path

from pycmore._xls import Cell, write_xls

HERE = Path(__file__).parent
SHEET = "Message"
HEADER: list[Cell] = [
    "MsgID", "TextForeColor", "TextForeBlink", "TextBackColor", "TextBackBlink", "TextSize",
    "Log", "Sound", "SoundFile", "SoundRepeat",
    "String1", "String2", "String3", "String4", "String5", "String6", "String7", "String8",
    "String9",
]  # fmt: skip
MARKER = "_DO NOT MODIFY THIS ROW_"
STARS = "*" * 256

# Colors are C-more's signed 32-bit ARGB values: blue (0, 0, 255) is -16776961, cyan
# (0, 255, 255) is -16711681, grey (128, 128, 128) is -8355712, white is -1, and orange
# (255, 128, 0) is -32768.
MESSAGES: list[list[Cell]] = [
    [20, -16776961, True, -16711681, False, 24, True, False, "", 1,
     'Pump 20 over "limit", stop', "Pumpe 20 über Grenze", "", "", "", "", "", "", ""],
    [21, -8355712, False, -1, True, 16, False, True, "", 2,
     "Valve 21 open; Ω check", "", "", "", "", "", "", "", ""],
    [22, -32768, True, -16776961, True, 12, True, True, "", 0,
     "Door 22", "Tür 22", "Porte 22", "Puerta 22", "Porta 22", "Deur 22", "Porta 22 (pt)",
     "Dörr 22", "Drzwi 22"],
]  # fmt: skip


def _schema_row() -> list[Cell]:
    row: list[Cell] = ["", "", False, "", False, "", False, False, "", ""]
    row.append(MARKER.ljust(256, "*"))
    row += [STARS] * 8
    return row


def _as_text(value: Cell) -> Cell:
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, int):
        return str(value)
    return value


def rows(as_text: bool) -> list[list[Cell]]:
    """Return the sheet rows, with every value as text if *as_text* is True."""
    body = [HEADER, _schema_row(), *MESSAGES]
    if as_text:
        return [[_as_text(v) for v in row] for row in body]
    return [list(row) for row in body]


def main() -> None:
    write_xls(HERE / "q5_messages_numbers.xls", SHEET, rows(as_text=False))
    write_xls(HERE / "q5_messages_text.xls", SHEET, rows(as_text=True))


if __name__ == "__main__":
    main()
