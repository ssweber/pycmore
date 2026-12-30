"""Read and write the Message Database `.xls` file of C-more.

C-more's Message Database dialog, Export and Import, exchange one sheet, `Message`, with one row
for each message. A message has a number, a text in each of nine languages, a text color and a
background color (each with a blink flag), a text size, a Log flag and a sound. A message text
can hold an embedded value: the live value of a tag. The text keeps the markup as it is. See
`docs/formats/messages.md` for the columns, the markup and what C-more never exports.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from ._common import (
    BLACK,
    FILL,
    FILL_WIDTH,
    GREY,
    LANGUAGE_COUNT,
    MARKER,
    OPT_OUT,
    check_bool,
    check_characters,
    check_int,
    check_length,
    check_str,
    check_type,
    has_palette_numbers,
    palette_color,
    refuse_palette_numbers,
    texts,
    unique_records,
)
from ._xls import Cell, build_xls, read_xls
from .colors import Color

__all__ = [
    "Message",
    "format_messages_xls",
    "read_messages_xls",
    "write_messages_xls",
]

SHEET = "Message"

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
    *[f"String{n}" for n in range(1, LANGUAGE_COUNT + 1)],
]
_COLUMNS = len(_HEADER)


@dataclass(frozen=True)
class Message:
    """One message of the Message Database.

    `number` is the MsgID, at least 1. `texts` holds String1 to String9, the text in each
    language. It accepts any sequence of up to nine strings and stores a tuple of nine, padded
    with "". An empty string is an empty cell. A text may hold embedded-value markup, which is kept as
    text. `text_color` and `back_color` are the message's colors, and `text_blink` and
    `back_blink` make them blink. `text_size` is the font size. `log` is the Log check box.
    `sound` is the Sound check box. `sound_file` is the file name that C-more exports, for
    example `1-SpeakerTest.wav<1>`, and it is empty for a built-in sound or for no sound.
    `sound_repeat` is the repeat count, and C-more exports 0 for a sound that loops.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `number` is below 1, or `texts` holds more than nine texts.
    """

    number: int
    texts: Sequence[str] = ("",) * LANGUAGE_COUNT
    text_color: Color = BLACK
    text_blink: bool = False
    back_color: Color = GREY
    back_blink: bool = False
    text_size: int = 12
    log: bool = False
    sound: bool = False
    sound_file: str = ""
    sound_repeat: int = 1

    def __post_init__(self) -> None:
        check_int("Message", "number", self.number)
        owner = f"Message {self.number}"
        if self.number < 1:
            raise ValueError(f"{owner}: C-more numbers messages from 1.")
        object.__setattr__(self, "texts", texts(self.texts, owner))
        for name in ("text_size", "sound_repeat"):
            check_int(owner, name, getattr(self, name))
        for name in ("text_color", "back_color"):
            check_type(owner, name, getattr(self, name), Color)
        for name in ("text_blink", "back_blink", "log", "sound"):
            check_bool(owner, name, getattr(self, name))
        check_str(owner, "sound_file", self.sound_file)


def _message_row(message: Message) -> list[Cell]:
    row: list[Cell] = [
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
    check_characters(f"Message {message.number}", zip(_HEADER, row, strict=True))
    return row


def _marker_row() -> list[Cell]:
    # The first ten cells, MsgID to SoundRepeat, hold the empty value of each column's type.
    # In String1, C-more writes the marker text padded to 256 characters with asterisks.
    # String2 to String9 hold 256 asterisks.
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
        MARKER.ljust(FILL_WIDTH, "*"),
        *[FILL] * (LANGUAGE_COUNT - 1),
    ]


#: The highest MsgID that C-more imports.
MAX_NUMBER = 999

#: The longest text that C-more imports, in any language.
MAX_TEXT = 200

#: The text sizes that C-more 9.03 imports.
_SIZES = range(1, 501)

#: The sound repeat counts that C-more 9.03 imports, also for a message without a sound.
_REPEATS = range(11)


def check_message_limits(message: Message) -> None:
    """Raise `ValueError` if C-more 9.03 does not import *message*, because a value is past a limit.

    It does not check for characters that an `.xls` file cannot have, such as a zero byte.
    """
    owner = f"Message {message.number}"
    if message.number > MAX_NUMBER:
        raise ValueError(
            f"{owner}: number is {message.number}. C-more refuses a MsgID above {MAX_NUMBER}. "
            + OPT_OUT
        )
    for column, text in enumerate(message.texts, 1):
        check_length(owner, f"String{column}", text, MAX_TEXT, markup=True)
    for name, allowed in (("text_size", _SIZES), ("sound_repeat", _REPEATS)):
        value = getattr(message, name)
        if value not in allowed:
            raise ValueError(
                f"{owner}: {name} is {value}. C-more accepts {allowed.start} to {allowed[-1]}. "
                + OPT_OUT
            )


def _colors(messages: Iterable[Message]) -> list[Color]:
    return [color for m in messages for color in (m.text_color, m.back_color)]


def _unique_messages(
    messages: Mapping[int, Message] | Iterable[Message], check_limits: bool = False
) -> dict[int, Message]:
    unique = unique_records(messages, Message, lambda message: message.number, "number")
    if check_limits:
        for message in unique.values():
            check_message_limits(message)
    return unique


def _for_file(
    messages: Mapping[int, Message] | Iterable[Message], check_limits: bool
) -> dict[int, Message]:
    """Return *messages* by number. With *check_limits*, refuse what the readers would misread."""
    unique = _unique_messages(messages, check_limits)
    if check_limits:
        refuse_palette_numbers("messages", _colors(unique.values()))
    return unique


def check_messages(messages: Mapping[int, Message]) -> None:
    """Raise what `format_messages_xls` raises for *messages*, except for their colors.

    `push` calls this. A message in the database of C-more 9.03 can have any color.
    """
    build_xls(SHEET, _rows(_unique_messages(messages, check_limits=True).values()))


def _rows(messages: Iterable[Message]) -> list[list[Cell]]:
    """Return the sheet rows of a Message Database file that holds *messages*.

    The result starts with the header row and C-more's marker row. A row follows for each
    message, in order. MsgID, the colors, TextSize and SoundRepeat are number cells, and
    TextForeBlink, TextBackBlink, Log and Sound are boolean cells, as in C-more's export.
    """
    return [list(_HEADER), _marker_row(), *[_message_row(m) for m in messages]]


def format_messages_xls(
    messages: Mapping[int, Message] | Iterable[Message], *, check_limits: bool = True
) -> bytes:
    """Return the bytes of a Message Database `.xls` file that holds *messages*.

    *messages* is the dict that `read_messages_xls` returns, or any iterable of `Message`
    objects. The rows keep the order of *messages*. MsgID, the colors, TextSize and
    SoundRepeat are number cells, and TextForeBlink, TextBackBlink, Log and Sound are boolean
    cells, as in C-more's export. C-more's Import, Message Database reads the file with "My
    file contains a Header Row" on.

    The function raises for a value that C-more refused to import: a number above 999, a text longer
    than 200 characters in any language, a `text_size` outside 1 to 500, and a `sound_repeat` outside
    0 to 10. It does not count embedded values, because C-more counts the text after it expands
    them. Pass *check_limits* False to write such a message anyway. The Numeric digit limits
    depend on the tag's data type and are not checked.

    Raises:
        TypeError: *messages* is a single message, a path or another value that is not a collection. Or an item is
            not a `Message`.
        ValueError: Two messages share a number, a message is past a limit that
            *check_limits* checks, a text has a control character, or the rows do not fit in an `.xls` file (cell length, row
            count, file size). A limit's message names the message.
    """
    return build_xls(SHEET, _rows(_for_file(messages, check_limits).values()))


def write_messages_xls(
    path: str | Path,
    messages: Mapping[int, Message] | Iterable[Message],
    *,
    check_limits: bool = True,
) -> int:
    """Write *messages* to a Message Database `.xls` file at *path*.

    The file holds the bytes of `format_messages_xls`, which says what *check_limits*
    refuses. Nothing is written if that function raises. Return the number of messages
    written.
    """
    unique = _for_file(messages, check_limits)
    Path(path).write_bytes(build_xls(SHEET, _rows(unique.values())))
    return len(unique)


def _parse_message(row: Sequence[Cell], where: str) -> Message:
    cells = dict(zip(_HEADER, row, strict=True))

    def whole(column: str) -> int:
        value = cells[column]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"column {column} holds {value!r}. Expected a number cell.")
        return value

    def flag(column: str) -> bool:
        value = cells[column]
        if not isinstance(value, bool):
            raise ValueError(f"column {column} holds {value!r}. Expected a boolean cell.")
        return value

    def text(column: str) -> str:
        value = cells[column]
        if not isinstance(value, str):
            raise ValueError(f"column {column} holds {value!r}. Expected a text cell.")
        return value

    try:
        return Message(
            number=whole("MsgID"),
            texts=tuple(text(f"String{n}") for n in range(1, LANGUAGE_COUNT + 1)),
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
        raise ValueError(f"{where}: {err}") from None


def read_messages_xls(path: str | Path) -> dict[int, Message]:
    """Read a Message Database `.xls` file and return its messages by number, in file order.

    The header row and the marker row are not part of the result. The export of the EA9 editor has a
    number from 0 to 127 for each color. If every color of the file is such a number, the function
    returns the colors of the EA9 palette.

    Raises:
        ValueError: The sheet or the header is not C-more's, the marker row is missing, a
            cell has the wrong type for its column, or two rows share a MsgID. The message
            names the file and, for a cell, the row and the column.
    """
    name = Path(path).name
    sheet, rows = read_xls(path)
    if sheet != SHEET:
        raise ValueError(f"{name} has the sheet {sheet!r}. A Message Database file has {SHEET!r}.")
    if not rows or rows[0] != _HEADER:
        raise ValueError(f"{name} does not start with the header row {','.join(_HEADER)}.")
    marker = rows[1][len(_HEADER) - LANGUAGE_COUNT] if len(rows) > 1 else None
    if not isinstance(marker, str) or marker.rstrip("*") != MARKER:
        raise ValueError(
            f"{name} has no {MARKER!r} row under the header. If C-more Micro exported this file, "
            "pycmore cannot read it."
        )
    messages: dict[int, Message] = {}
    for number, cells in enumerate(rows[2:], 3):
        where = f"{name} row {number}"
        if len(cells) != _COLUMNS:
            raise ValueError(f"{where} has {len(cells)} cells. Expected {_COLUMNS}.")
        message = _parse_message(cells, where)
        if message.number in messages:
            raise ValueError(f"{where} repeats the MsgID {message.number}.")
        messages[message.number] = message
    if not has_palette_numbers(_colors(messages.values())):
        return messages
    return {
        number: replace(
            m, text_color=palette_color(m.text_color), back_color=palette_color(m.back_color)
        )
        for number, m in messages.items()
    }
