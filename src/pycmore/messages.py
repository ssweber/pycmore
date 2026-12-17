"""Read and write the Message Database `.xls` file of C-more.

C-more's Message Database dialog, Export and Import, exchange one sheet, `Message`, with one row
for each message. A message has a number, a text in each of nine languages, a text color and a
background color (each with a blink flag), a text size, a Log flag and a sound. A message text
can hold an embedded value: the live value of a tag. The text keeps the markup as it is. See
`docs/formats/messages.md` for the columns, the markup and what C-more never exports.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ._xls import Cell, read_xls, write_xls
from .colors import Color

__all__ = [
    "MAX_MESSAGES_PER_OBJECT",
    "MESSAGE_LANGUAGES",
    "Message",
    "format_messages_rows",
    "read_messages_xls",
    "write_messages_xls",
]

SHEET = "Message"
MESSAGE_LANGUAGES = 9
# A Message Display object shows up to 255 messages.
MAX_MESSAGES_PER_OBJECT = 255

_HEADER: list[str] = [
    "MsgID",
    "TextForeColor",
    "TextForeBlink",
    "TextBackColor",
    "TextBackBlink",
    "TextSize",
    "Log",
    "Sound",
    "SoundFile",
    "SoundRepeat",
    *[f"String{n}" for n in range(1, MESSAGE_LANGUAGES + 1)],
]
_COLUMNS = len(_HEADER)
_MARKER = "_DO NOT MODIFY THIS ROW_"
_FILL_WIDTH = 256
# C-more's default colors for a new message: black text on grey.
_BLACK = Color(0, 0, 0)
_GREY = Color.from_cmore(-3750970)


@dataclass(frozen=True)
class Message:
    """One message of the Message Database.

    `number` is the MsgID. `texts` holds String1 to String9, the text in each language, and an
    empty string is an empty cell. A text may hold embedded-value markup, which is kept as
    text. `text_color` and `back_color` are the message's colors, and `text_blink` and
    `back_blink` make them blink. `text_size` is the font size. `log` is the Log check box.
    `sound` is the Sound check box. `sound_file` is the file name that C-more exports, for
    example `1-SpeakerTest.wav<1>`, and it is empty for a built-in sound or for no sound.
    `sound_repeat` is the repeat count, and C-more exports 0 for a sound that loops.
    """

    number: int
    texts: tuple[str, ...] = ("",) * MESSAGE_LANGUAGES
    text_color: Color = _BLACK
    text_blink: bool = False
    back_color: Color = _GREY
    back_blink: bool = False
    text_size: int = 12
    log: bool = False
    sound: bool = False
    sound_file: str = ""
    sound_repeat: int = 1

    def __post_init__(self) -> None:
        if isinstance(self.texts, str):
            raise TypeError(f"Message {self.number} has texts {self.texts!r}. Pass nine strings.")
        texts = tuple(self.texts)
        if len(texts) != MESSAGE_LANGUAGES:
            raise ValueError(
                f"Message {self.number} has {len(texts)} texts. A message has {MESSAGE_LANGUAGES}."
            )
        for n, text in enumerate(texts, 1):
            if not isinstance(text, str):
                raise TypeError(f"Message {self.number}, String{n} is {text!r}. Pass a string.")
        object.__setattr__(self, "texts", texts)
        for name in ("number", "text_size", "sound_repeat"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"Message {self.number}: {name} is {value!r}. Pass an integer.")
            if value < 0:
                raise ValueError(f"Message {self.number}: {name} is {value}. It cannot be below 0.")
        for name in ("text_color", "back_color"):
            if not isinstance(getattr(self, name), Color):
                raise TypeError(f"Message {self.number}: {name} must be a Color.")
        for name in ("text_blink", "back_blink", "log", "sound"):
            if not isinstance(getattr(self, name), bool):
                raise TypeError(f"Message {self.number}: {name} must be True or False.")
        if not isinstance(self.sound_file, str):
            raise TypeError(f"Message {self.number}: sound_file must be a string.")


def _message_row(message: Message) -> list[Cell]:
    return [
        message.number,
        message.text_color.to_cmore(),
        message.text_blink,
        message.back_color.to_cmore(),
        message.back_blink,
        message.text_size,
        message.log,
        message.sound,
        message.sound_file,
        message.sound_repeat,
        *message.texts,
    ]


def _marker_row() -> list[Cell]:
    # The first ten cells, MsgID to SoundRepeat, hold the empty value of each column's type. In String1, C-more
    # writes the marker text padded to 256 characters with asterisks. String2 to String9 hold
    # 256 asterisks.
    return [
        "",
        "",
        False,
        "",
        False,
        "",
        False,
        False,
        "",
        "",
        _MARKER.ljust(_FILL_WIDTH, "*"),
        *["*" * _FILL_WIDTH] * (MESSAGE_LANGUAGES - 1),
    ]


def format_messages_rows(messages: Iterable[Message]) -> list[list[Cell]]:
    """Return the sheet rows of a Message Database file that holds *messages*.

    The result starts with the header row and C-more's marker row. A row follows for each
    message, in order. MsgID, the colors, TextSize and SoundRepeat are number cells, and
    TextForeBlink, TextBackBlink, Log and Sound are boolean cells, as in C-more's export.

    Raises:
        TypeError: An item is not a `Message`.
        ValueError: Two messages share a number.
    """
    listed = list(messages)
    seen: set[int] = set()
    for message in listed:
        if not isinstance(message, Message):
            raise TypeError(f"Expected a Message, got {message!r}.")
        if message.number in seen:
            raise ValueError(f"Two messages have the number {message.number}.")
        seen.add(message.number)
    return [list(_HEADER), _marker_row(), *[_message_row(m) for m in listed]]


def write_messages_xls(path: str | os.PathLike[str], messages: Iterable[Message]) -> None:
    """Write *messages* to a Message Database `.xls` file at *path*.

    C-more's Import, Message Database reads the file with "My file contains a Header Row" on.

    Raises:
        TypeError: An item is not a `Message`.
        ValueError: Two messages share a number, or the rows do not fit in an `.xls` file
            (cell length, row count, file size).
    """
    write_xls(path, SHEET, format_messages_rows(messages))


def _parse_message(row: Sequence[Cell], where: str) -> Message:
    cells = dict(zip(_HEADER, row, strict=True))

    def whole(column: str) -> int:
        value = cells[column]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{where}, column {column} holds {value!r}. Expected a number cell.")
        return value

    def flag(column: str) -> bool:
        value = cells[column]
        if not isinstance(value, bool):
            raise ValueError(f"{where}, column {column} holds {value!r}. Expected a boolean cell.")
        return value

    def text(column: str) -> str:
        value = cells[column]
        if not isinstance(value, str):
            raise ValueError(f"{where}, column {column} holds {value!r}. Expected a text cell.")
        return value

    try:
        return Message(
            number=whole("MsgID"),
            texts=tuple(text(f"String{n}") for n in range(1, MESSAGE_LANGUAGES + 1)),
            text_color=Color.from_cmore(whole("TextForeColor")),
            text_blink=flag("TextForeBlink"),
            back_color=Color.from_cmore(whole("TextBackColor")),
            back_blink=flag("TextBackBlink"),
            text_size=whole("TextSize"),
            log=flag("Log"),
            sound=flag("Sound"),
            sound_file=text("SoundFile"),
            sound_repeat=whole("SoundRepeat"),
        )
    except ValueError as err:
        raise ValueError(f"{where}: {err}") from err


def read_messages_xls(path: str | os.PathLike[str]) -> list[Message]:
    """Read a Message Database `.xls` file and return its messages in file order.

    The header row and the marker row are not part of the result.

    Raises:
        ValueError: The sheet or the header is not C-more's, the marker row is missing, a
            cell has the wrong type for its column, or two rows share a MsgID.
    """
    sheet, rows = read_xls(path)
    if sheet != SHEET:
        raise ValueError(f"{path} has the sheet {sheet!r}. A Message Database file has {SHEET!r}.")
    if not rows or rows[0] != _HEADER:
        raise ValueError(f"{path} does not start with the header row {','.join(_HEADER)}.")
    marker = rows[1][len(_HEADER) - MESSAGE_LANGUAGES] if len(rows) > 1 else None
    if not isinstance(marker, str) or marker.rstrip("*") != _MARKER:
        raise ValueError(f"{path} has no {_MARKER!r} row under the header.")
    messages: list[Message] = []
    seen: set[int] = set()
    for number, cells in enumerate(rows[2:], 3):
        where = f"{path}, row {number}"
        if len(cells) != _COLUMNS:
            raise ValueError(f"{where} has {len(cells)} cells. Expected {_COLUMNS}.")
        message = _parse_message(cells, where)
        if message.number in seen:
            raise ValueError(f"{where} repeats the MsgID {message.number}.")
        seen.add(message.number)
        messages.append(message)
    return messages
