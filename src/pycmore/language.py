"""Read and write the Language Edit `.xls` file of C-more.

C-more's File, Export, Language Edit writes one sheet, `Lang`, with the columns `Key1`,
`Key2`, `Key3`, `Language1` to `Language9` and `Key4`. Each row names a text and holds that
text in the nine languages:

- A screen object's property: Key1 is the screen's name, Key2 the object's name and Key3 the
  property (`OnText`, `OffText`, `LabelText`).
- A message: Key1 is `<Message>`, Key2 the message number and Key3 `Text`.
- The text of an alarm event: Key1 is `<AlarmActionAlarm>`, Key2 the event number and Key3
  `Text`.

C-more matches an imported row to its text by Key1, Key2 and Key3. It ignores Key4 and the
order of the rows. See `docs/formats/language.md` for the observations behind these rules.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ._xls import read_text_xls, write_xls

__all__ = [
    "ALARM_SCREEN",
    "LANGUAGE_COUNT",
    "MESSAGE_SCREEN",
    "LanguageKey",
    "LanguageRow",
    "format_language_rows",
    "read_language_xls",
    "write_language_xls",
]

SHEET = "Lang"
LANGUAGE_COUNT = 9
MESSAGE_SCREEN = "<Message>"
ALARM_SCREEN = "<AlarmActionAlarm>"

_HEADER = [
    "Key1",
    "Key2",
    "Key3",
    *[f"Language{n}" for n in range(1, LANGUAGE_COUNT + 1)],
    "Key4",
]
_MARKER = "_DO NOT MODIFY THIS ROW_"
# C-more fills the nine language cells and the Key4 cell of the marker row with 256 asterisks.
_MARKER_FILL = "*" * 256
_KEY4_WIDTH = 10
_COLUMNS = len(_HEADER)


@dataclass(frozen=True)
class LanguageKey:
    """What C-more matches an imported row by: Key1, Key2 and Key3.

    `screen` is Key1. It is the screen's name, `<Message>` or `<AlarmActionAlarm>`. When two
    screens share a name, C-more writes `1:Main Panel` and `2:Main Panel`, and `screen` holds
    that text as it is. `name` is Key2, the object's name or the message or event number.
    `property` is Key3.
    """

    screen: str
    name: str
    property: str

    def __post_init__(self) -> None:
        for field, value in (
            ("screen", self.screen),
            ("name", self.name),
            ("property", self.property),
        ):
            if not isinstance(value, str):
                raise TypeError(f"LanguageKey.{field} is {value!r}. Pass a string.")
            if not value:
                raise ValueError(f"LanguageKey.{field} is empty. C-more matches rows by this key.")
        if self.screen == _MARKER:
            raise ValueError(f"LanguageKey.screen is {_MARKER!r}, which names C-more's marker row.")


@dataclass(frozen=True)
class LanguageRow:
    """One Language Edit row: the text it names and that text in each of the nine languages.

    `texts` holds Language1 to Language9 in order. An empty string is an empty cell. The row's
    Key4 is not a field. `write_language_xls` numbers the rows from 1 in the order it
    receives them.
    """

    key: LanguageKey
    texts: tuple[str, ...]

    def __post_init__(self) -> None:
        if isinstance(self.texts, str):
            raise TypeError(f"{self.key} has texts {self.texts!r}. Pass nine strings, not one.")
        texts = tuple(self.texts)
        if len(texts) != LANGUAGE_COUNT:
            raise ValueError(f"{self.key} has {len(texts)} texts. A row has {LANGUAGE_COUNT}.")
        for number, text in enumerate(texts, 1):
            if not isinstance(text, str):
                raise TypeError(f"{self.key}, Language{number} is {text!r}. Pass a string.")
        object.__setattr__(self, "texts", texts)

    @property
    def kind(self) -> str:
        """`"message"`, `"alarm"` or `"object"`, from the row's Key1."""
        if self.key.screen == MESSAGE_SCREEN:
            return "message"
        if self.key.screen == ALARM_SCREEN:
            return "alarm"
        return "object"


def _rows_of(
    rows: Iterable[LanguageRow] | Mapping[LanguageKey, LanguageRow],
) -> list[LanguageRow]:
    listed = list(rows.values() if isinstance(rows, Mapping) else rows)
    seen: set[LanguageKey] = set()
    for row in listed:
        if not isinstance(row, LanguageRow):
            raise TypeError(f"Expected a LanguageRow, got {row!r}.")
        if row.key in seen:
            raise ValueError(
                f"Two rows have the key {row.key}. C-more matches rows by Key1, Key2 and Key3,"
                " so each key may appear once."
            )
        seen.add(row.key)
    return listed


def format_language_rows(
    rows: Iterable[LanguageRow] | Mapping[LanguageKey, LanguageRow],
) -> list[list[str]]:
    """Return the sheet rows of a Language Edit file that holds *rows*.

    The result starts with the header row and C-more's marker row. A row of *rows* follows
    for each `LanguageRow`, in order, with its Key4 set to its position (1, 2, ...) in ten
    digits. C-more numbers its own export the same way.

    Raises:
        ValueError: Two rows share a key.
    """
    out = [
        list(_HEADER),
        [_MARKER, "", "", *[_MARKER_FILL] * (LANGUAGE_COUNT + 1)],
    ]
    for number, row in enumerate(_rows_of(rows), 1):
        k = row.key
        out.append([k.screen, k.name, k.property, *row.texts, f"{number:0{_KEY4_WIDTH}d}"])
    return out


def write_language_xls(
    path: str | os.PathLike[str],
    rows: Iterable[LanguageRow] | Mapping[LanguageKey, LanguageRow],
) -> None:
    """Write *rows* to a Language Edit `.xls` file at *path*.

    C-more's File, Import, Language Edit reads the file with "My file contains a Header Row"
    on. What C-more does with a row whose key names nothing in the project is not known yet;
    #16 tests it.

    Raises:
        ValueError: Two rows share a key, or the rows do not fit in an `.xls` file (cell
            length, row count, file size).
    """
    write_xls(path, SHEET, format_language_rows(rows))


def read_language_xls(path: str | os.PathLike[str]) -> dict[LanguageKey, LanguageRow]:
    """Read a Language Edit `.xls` file and return its rows, keyed by Key1 to Key3.

    The dict keeps the order of the file. The marker row and the Key4 column are not part of
    the result.

    Raises:
        ValueError: The header is not C-more's, the marker row is missing, a row has no
            Key1, Key2 or Key3, or two rows share a key.
    """
    sheet, sheet_rows = read_text_xls(path)
    if sheet != SHEET:
        raise ValueError(f"{path} has the sheet {sheet!r}. A Language Edit file has {SHEET!r}.")
    if not sheet_rows or sheet_rows[0] != _HEADER:
        raise ValueError(f"{path} does not start with the header row {','.join(_HEADER)}.")
    if len(sheet_rows) < 2 or sheet_rows[1][0] != _MARKER:
        raise ValueError(f"{path} has no {_MARKER!r} row under the header.")

    result: dict[LanguageKey, LanguageRow] = {}
    for number, cells in enumerate(sheet_rows[2:], 3):
        if len(cells) != _COLUMNS:
            raise ValueError(f"{path}, row {number} has {len(cells)} cells. Expected {_COLUMNS}.")
        try:
            key = LanguageKey(*cells[:3])
        except ValueError as err:
            raise ValueError(f"{path}, row {number}: {err}") from err
        if key in result:
            raise ValueError(f"{path}, row {number} repeats the key {key}.")
        result[key] = LanguageRow(key, tuple(cells[3 : 3 + LANGUAGE_COUNT]))
    return result
