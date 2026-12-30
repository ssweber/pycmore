"""Read and write the Language Edit `.xls` file of C-more.

C-more's File, Export, Language Edit writes one sheet, `Lang`, with the columns `Key1`,
`Key2`, `Key3`, `Language1` to `Language9` and `Key4`. Each row names a text and holds that
text in the nine languages:

- A screen object's property: Key1 is the screen's name, Key2 the object's name and Key3 the
  property (`OnText`, `OffText`, `LabelText`).
- One of several texts of a screen object, such as the text of the second button of a selector.
  Key3 ends with `Array`, as `OnTextArray` does, and Key4 ends with the index of the text,
  counted from 0: `0000000049|1`.
- A message: Key1 is `<Message>`, Key2 the message number and Key3 `Text`.
- The text of an Alarm action: Key1 is `<AlarmActionAlarm>` and Key3 `Text`. Key2 is not
  the event number. It is the number of the Alarm action, which C-more counts from 1 over
  the project.
- The title or text of a Message Box action: Key1 is `<AlarmActionMsgBox>`, Key2 the number
  of the Message Box action, counted in the same way, and Key3 `Title` or `Text`.

C-more matches an imported row to its text by Key1, Key2, Key3 and the index in Key4. It
ignores the row number at the start of Key4, and the order of the rows. See
`docs/formats/language.md` for the observations behind these rules.

`set_language_text` changes one language's text in many messages, events or Language Edit
rows at once.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, overload

from ._common import (
    FILL,
    LANGUAGE_COUNT,
    MARKER,
    check_bool,
    check_characters,
    check_int,
    check_length,
    collection,
    unique_records,
)
from ._common import texts as to_texts
from ._xls import build_xls, read_xls, text_rows_of
from .events import AlarmAction, Event
from .messages import Message

__all__ = [
    "ALARM_SCREEN",
    "MESSAGE_BOX_SCREEN",
    "MESSAGE_SCREEN",
    "LanguageKey",
    "LanguageRow",
    "format_language_xls",
    "read_language_xls",
    "set_language_text",
    "write_language_xls",
]

SHEET = "Lang"
MESSAGE_SCREEN = "<Message>"
"""The `screen` of a `LanguageKey` that names a message's text."""
ALARM_SCREEN = "<AlarmActionAlarm>"
"""The `screen` of a `LanguageKey` that names the text of an Alarm action."""
MESSAGE_BOX_SCREEN = "<AlarmActionMsgBox>"
"""The `screen` of a `LanguageKey` that names the title or text of a Message Box action."""

_HEADER = [
    "Key1",
    "Key2",
    "Key3",
    *[f"Language{n}" for n in range(1, LANGUAGE_COUNT + 1)],
    "Key4",
]
_KEY4_WIDTH = 10
#: The index at the end of a Key4. The end can also be a text, as in `0000000014|PUSHBUTTON`.
_INDEX = re.compile(r"\|([0-9]+)\Z")
#: The end of each Key3 whose rows have an index in Key4. In every export that C-more wrote for
#: pycmore's tests, the rows of these properties have an index, and no other rows do.
_ARRAY = "Array"
_COLUMNS = len(_HEADER)


@dataclass(frozen=True)
class LanguageKey:
    """What C-more matches an imported row by: Key1, Key2, Key3 and the index in Key4.

    `screen` is Key1. It is the screen's name, `<Message>`, `<AlarmActionAlarm>` or
    `<AlarmActionMsgBox>`. When two screens share a name, C-more writes `1:Main Panel` and
    `2:Main Panel`, and `screen` holds that text as it is. It is empty for a screen without a title,
    such as a popup. `name` is Key2: the object's
    name, the message number, or the number of an Alarm or Message Box action. C-more counts
    those actions from 1 over the project, so an alarm's number is not its event number.
    `property` is Key3.

    `index` is for a property with several texts, such as the `OnTextArray` of a selector. The
    names of these properties end with `Array`. `index` counts the texts from 0, so
    ``LanguageKey("Pumps", "SE_Mode", "OnTextArray", 1)`` is the text of the second button. It is
    not the number that the tag has for that text. For any other property, `index` is None.

    Raises:
        TypeError: `screen`, `name` or `property` is not a string, or `index` is not a whole number.
        ValueError: `name` or `property` is empty, `screen` is the text of C-more's marker
            row, `index` is negative, `property` ends with `Array` and `index` is None, or another
            property has an `index`.
    """

    screen: str
    name: str
    property: str
    index: int | None = None

    def __post_init__(self) -> None:
        for part, value in (
            ("screen", self.screen),
            ("name", self.name),
            ("property", self.property),
        ):
            if not isinstance(value, str):
                raise TypeError(f"LanguageKey.{part} is {value!r}. Pass a string.")
            # A screen can have no title. C-more exports and imports its rows with an empty Key1.
            if not value and part != "screen":
                raise ValueError(f"LanguageKey.{part} is empty. C-more matches rows by this key.")
        if self.screen == MARKER:
            raise ValueError(f"LanguageKey.screen is {MARKER!r}, which names C-more's marker row.")
        if self.index is not None:
            check_int("LanguageKey", "index", self.index)
            if self.index < 0:
                raise ValueError(f"LanguageKey.index is {self.index}. The first text has index 0.")
            if not self.property.endswith(_ARRAY):
                raise ValueError(
                    f"{self.screen} / {self.name} / {self.property} is one text, and index is "
                    f"{self.index}. Leave out the index. Only a property whose name ends with "
                    f"{_ARRAY!r} has one."
                )
        elif self.property.endswith(_ARRAY):
            raise ValueError(
                f"{self.screen} / {self.name} / {self.property} has several texts. Pass the index "
                "of one of them. The first text has index 0."
            )

    def __str__(self) -> str:
        """Return the parts as an error message names them, such as `Pumps / PB_Start / OnText`."""
        text = f"{self.screen} / {self.name} / {self.property}"
        return text if self.index is None else f"{text} / {self.index}"


@dataclass(frozen=True)
class LanguageRow:
    """One Language Edit row: the text it names and that text in each of the nine languages.

    `texts` holds Language1 to Language9 in order. It accepts any sequence of up to nine
    strings and stores a tuple of nine, padded with "". An empty string is an empty cell. The
    number of the row is not a field. `write_language_xls` numbers the rows from 1 in the order it
    receives them.

    `was_empty` is True if Language1 was empty in the file that `read_language_xls` read. The
    writers then accept an empty Language1 of a screen object without *allow_empty_object_text*.
    They cannot check that the text is empty in the project too. That is certain only for an
    unchanged export of the same project. `set_language_text` sets `was_empty` to False if it
    writes a text into Language1, and otherwise keeps it. `dataclasses.replace` keeps it.
    `was_empty` does not count when you compare two rows.

    Raises:
        TypeError: `key` is not a `LanguageKey`, `texts` is not a sequence of strings, or
            `was_empty` is not True or False.
        ValueError: `texts` holds more than nine texts.
    """

    key: LanguageKey
    texts: Sequence[str]
    was_empty: bool = field(default=False, compare=False, repr=False, kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.key, LanguageKey):
            raise TypeError(f"LanguageRow.key is {self.key!r}. Pass a LanguageKey.")
        check_bool("LanguageRow", "was_empty", self.was_empty)
        object.__setattr__(self, "texts", to_texts(self.texts, str(self.key)))

    @property
    def kind(self) -> str:
        """`"message"`, `"alarm"`, `"message_box"` or `"object"`, from the row's Key1.

        `"message_box"` is a Title or Text row of a Message Box action. Any Key1 that is not
        `<Message>`, `<AlarmActionAlarm>` or `<AlarmActionMsgBox>` is a screen object's.
        """
        if self.key.screen == MESSAGE_SCREEN:
            return "message"
        if self.key.screen == ALARM_SCREEN:
            return "alarm"
        if self.key.screen == MESSAGE_BOX_SCREEN:
            return "message_box"
        return "object"


def _unique_rows(
    rows: Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow],
) -> dict[LanguageKey, LanguageRow]:
    return unique_records(rows, LanguageRow, lambda row: row.key, "key")


#: The longest text that C-more imports, by screen object property. No run refused an OnText, so it
#: is not checked.
_OBJECT_LIMITS = {"OffText": 500, "LabelText": 40}

#: The longest text that C-more imports for a message row and for an alarm row. No run
#: measured a limit for a Message Box row, so it is not checked.
_KIND_LIMITS = {"message": 200, "alarm": 64}


def text_limit(row: LanguageRow) -> int | None:
    """Return the most characters that C-more imports for each text of *row*, or None if none is known.

    `without_embedded` says what counts.
    """
    if row.kind == "object":
        return _OBJECT_LIMITS.get(row.key.property)
    return _KIND_LIMITS.get(row.kind)


def _check_limits(row: LanguageRow) -> None:
    limit = text_limit(row)
    if limit is not None:
        for number, text in enumerate(row.texts, 1):
            check_length(str(row.key), f"Language{number}", text, limit, markup=True)


def _checked_rows(
    rows: Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow],
    allow_empty_object_text: bool,
    check_limits: bool,
) -> dict[LanguageKey, LanguageRow]:
    unique = _unique_rows(rows)
    if check_limits:
        for row in unique.values():
            _check_limits(row)
    if not allow_empty_object_text:
        for row in unique.values():
            if row.kind == "object" and row.texts[0] == "" and not row.was_empty:
                raise ValueError(
                    f"{row.key} has an empty Language1. C-more can end after an import that "
                    "empties Language1 of a screen object. If the text is empty in the project "
                    "too, pass the row that read_language_xls returned for C-more's export. Pass "
                    "allow_empty_object_text=True to write it anyway."
                )
    return unique


def _rows(rows: Iterable[LanguageRow]) -> list[list[str]]:
    """Return the sheet rows of a Language Edit file that holds *rows*.

    The result starts with the header row and C-more's marker row. A row of *rows* follows
    for each `LanguageRow`, in order. Its Key4 is the number of the row (1, 2, ...) in ten
    digits, and `|` and the index if the key has one. C-more's own export has the same form.
    """
    out = [
        list(_HEADER),
        [MARKER, "", "", *[FILL] * (LANGUAGE_COUNT + 1)],
    ]
    for number, row in enumerate(rows, 1):
        k = row.key
        key4 = f"{number:0{_KEY4_WIDTH}d}" + ("" if k.index is None else f"|{k.index}")
        cells = [k.screen, k.name, k.property, *row.texts, key4]
        check_characters(str(k), zip(_HEADER, cells, strict=True))
        out.append(cells)
    return out


def format_language_xls(
    rows: Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow],
    *,
    allow_empty_object_text: bool = False,
    check_limits: bool = True,
) -> bytes:
    """Return the bytes of a Language Edit `.xls` file that holds *rows*.

    *rows* is the dict that `read_language_xls` returns, or any iterable of `LanguageRow`
    objects. The rows keep the order of *rows*, and Key4 numbers them from 1. Every cell is
    a text cell, as in C-more's export. C-more's File, Import, Language Edit reads the file
    with "My file contains a Header Row" on. C-more refuses a row whose object is not in the
    project, and imports the other rows.

    A screen object's row with an empty Language1 is refused unless its `was_empty` or
    *allow_empty_object_text* is true. After an import that emptied such a text, C-more 9.03
    ended in some runs. Message, alarm and Message Box rows may be empty. C-more
    exported an empty Title for a Message Box action that has no title.

    A row is refused if one of its nine texts is longer than C-more imports. The limits are 500
    characters for an `OffText`, 40 for a `LabelText`, 200 for a message row and 64 for an alarm
    row. Embedded values are not counted. `OnText`, other properties, and the Title and Text of a
    Message Box row are not checked, because no run showed C-more refuse them. Pass *check_limits*
    False to write such a row anyway.

    Raises:
        TypeError: *rows* is a single row, a path or another value that is not a collection. Or an item is not a `LanguageRow`.
        ValueError: Two rows share a key, the Language1 of a screen object's row is empty and
            neither `was_empty` nor *allow_empty_object_text* is true, a text is past a limit
            that *check_limits* checks, a text has a control character, or the rows do not fit in an `.xls` file (cell length, row
            count, file size).
    """
    unique = _checked_rows(rows, allow_empty_object_text, check_limits)
    return build_xls(SHEET, _rows(unique.values()))


def write_language_xls(
    path: str | Path,
    rows: Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow],
    *,
    allow_empty_object_text: bool = False,
    check_limits: bool = True,
) -> int:
    """Write *rows* to a Language Edit `.xls` file at *path*.

    The file holds the bytes of `format_language_xls`, which says what is refused. Nothing
    is written if that function raises. Return the number of rows written.
    """
    unique = _checked_rows(rows, allow_empty_object_text, check_limits)
    Path(path).write_bytes(build_xls(SHEET, _rows(unique.values())))
    return len(unique)


def read_language_xls(path: str | Path) -> dict[LanguageKey, LanguageRow]:
    """Read a Language Edit `.xls` file and return its rows, keyed by `LanguageKey`.

    The dict keeps the order of the file. The marker row and the row numbers in Key4 are not
    part of the result.

    Raises:
        ValueError: The file is not one of Language Edit, the header is not C-more's, the marker
            row is missing, a row has no Key2 or Key3, a row whose Key3 ends with `Array` has no
            index in Key4, another row has an index there, or two rows share a key. The message
            names the file and, for a row, its number.
    """
    name = Path(path).name
    sheet, cells_of_rows = read_xls(path)
    if sheet != SHEET:
        raise ValueError(
            f"{name} is not a Language Edit file. It has the sheet {sheet!r}, and C-more names that of a "
            f"Language Edit file {SHEET!r}."
        )
    sheet_rows = text_rows_of(path, sheet, cells_of_rows)
    if not sheet_rows or sheet_rows[0] != _HEADER:
        raise ValueError(f"{name} does not start with the header row {','.join(_HEADER)}.")
    if len(sheet_rows) < 2 or sheet_rows[1][0] != MARKER:
        raise ValueError(f"{name} has no {MARKER!r} row under the header.")

    result: dict[LanguageKey, LanguageRow] = {}
    for number, cells in enumerate(sheet_rows[2:], 3):
        where = f"{name} row {number}"
        if len(cells) != _COLUMNS:
            raise ValueError(f"{where} has {len(cells)} cells. Expected {_COLUMNS}.")
        try:
            index = _INDEX.search(cells[-1])
            if index and not cells[2].endswith(_ARRAY):
                # The Key4 of another property can end with a text of C-more's editor. In every
                # export of C-more, the row has that text too.
                if index[1] not in cells[3 : 3 + LANGUAGE_COUNT]:
                    raise ValueError(
                        f"Key4 has the index {index[1]}, and pycmore knows no index for the property "
                        f"{cells[2]!r}. Remove the row, and change this text in C-more."
                    )
                index = None
            key = LanguageKey(*cells[:3], int(index[1]) if index else None)
        except ValueError as err:
            raise ValueError(f"{where}: {err}") from err
        if key in result:
            raise ValueError(f"{where} repeats the key {key}.")
        texts = cells[3 : 3 + LANGUAGE_COUNT]
        result[key] = LanguageRow(key, texts, was_empty=texts[0] == "")
    return result


# ---------------------------------------------------------------------------- one language


def _with_text(record: Any, language: int, text: str) -> Any:
    if isinstance(record, Event):
        index = next(
            (i for i, action in enumerate(record.actions) if isinstance(action, AlarmAction)),
            None,
        )
        if index is None:
            raise ValueError(
                f"Event {record.number} has no AlarmAction, so it has no alarm text to set."
            )
        actions = list(record.actions)
        actions[index] = _with_text(actions[index], language, text)
        return replace(record, actions=actions)
    new = list(record.texts)
    new[language - 1] = text
    if isinstance(record, LanguageRow) and language == 1 and text:
        # After an import of this row, the text in the project is not empty.
        return replace(record, texts=new, was_empty=False)
    return replace(record, texts=new)


# The identity of each kind of record that set_language_text accepts, and its name in a message.
_IDENTITIES: dict[type, tuple[Any, str]] = {
    Message: (lambda message: message.number, "number"),
    Event: (lambda event: event.number, "number"),
    LanguageRow: (lambda row: row.key, "key"),
}


@overload
def set_language_text(
    records: Mapping[int, Message] | Iterable[Message],
    language: int,
    texts: Mapping[int, str],
) -> dict[int, Message]: ...


@overload
def set_language_text(
    records: Mapping[int, Event] | Iterable[Event],
    language: int,
    texts: Mapping[int, str],
) -> dict[int, Event]: ...


@overload
def set_language_text(
    records: Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow],
    language: int,
    texts: Mapping[LanguageKey, str],
) -> dict[LanguageKey, LanguageRow]: ...


def set_language_text(
    records: Any,
    language: int,
    texts: Mapping[Any, str],
) -> dict[Any, Any]:
    """Return *records* with the text of one language set from *texts*.

    *records* holds `Message`, `Event` or `LanguageRow` objects, all of one kind. It is the
    dict that a reader returns, or any iterable. *language* is 1 to 9. *texts* maps a
    record's identity to its new text in that language: a message or event number, or a
    `LanguageKey`. For an event, the text is the Alarm action's text.

    The result is a new dict keyed by identity, in the order of *records*. A record that
    *texts* does not name is in the result unchanged. Every other language of every record
    keeps its text. Pass "" to empty a language's text.

    Raises:
        TypeError: *records* is a single record, a path or another value that is not a collection. Or the
            records are not all `Message`, all `Event` or all `LanguageRow` objects, or a text is not a string.
        ValueError: *language* is not 1 to 9, two records share an identity, *texts*
            names a record that *records* does not hold, or it names an event with no
            Alarm action.
    """
    check_int("set_language_text", "language", language)
    if not 1 <= language <= LANGUAGE_COUNT:
        raise ValueError(f"language is {language}. Pass 1 to {LANGUAGE_COUNT}.")
    if not isinstance(records, Mapping):
        expected = "a list of Message, Event or LanguageRow records"
        records = list(collection(records, Message, expected=expected))
    items = list(records.values()) if isinstance(records, Mapping) else records
    if not items:
        by_key: dict[Any, Any] = {}
    else:
        kind = type(items[0])
        if kind not in _IDENTITIES:
            raise TypeError(f"Expected a Message, an Event or a LanguageRow, got {items[0]!r}.")
        identity, noun = _IDENTITIES[kind]
        by_key = unique_records(records, kind, identity, noun)
    unknown = [key for key in texts if key not in by_key]
    if unknown:
        raise ValueError(
            f"texts names {', '.join(repr(key) for key in unknown)}, which the records do not "
            "hold. Add the records, or remove these keys from texts."
        )
    return {
        key: _with_text(record, language, texts[key]) if key in texts else record
        for key, record in by_key.items()
    }
