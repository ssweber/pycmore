"""The messages of a C-more Micro project, and the rows that hold them.

A project has them in the table Message of its Jet database. The table has the columns of C-more 9.03, but
two of them have other numbers. A color is a number of the palette. The size of a text is a place in
`MESSAGE_FONTS`. The runs of the simulator of an EA3-T4CL on December 24, 2026 showed both, and the limits
`MAX_NUMBER` and `MAX_TEXT`.
"""

from __future__ import annotations

import re
import tempfile
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .._common import LANGUAGE_COUNT, unique_records
from ..live._editors import MICRO_LIMITS
from ..live._jet import JetDatabase, JetError
from ..live._project import _QUERIES, _STRINGS, _p, insert
from ._fonts import Font, _cell_size, cell
from ._schema import COLOR
from ._source import _DATABASE_HEAD
from ._values import shown

# The fonts by the number in the column TextSize.
MESSAGE_FONTS = tuple(
    Font(name, _cell_size(size[1]))
    for name in (
        "KOYO6x6LO",
        "KOYO6x6LOB",
        "KOYO6x8LO",
        "KOYO8x16LO",
        "KOYO16x16LO",
        "KOYO32x16LO",
        "KOYO32x32LO",
        "KOYO4x6LO",
        "KOYO8x32LO",
        "KOYO8x64LO",
        "KOYO16x32LO",
        "KOYO16x64LO",
        "KOYO32x64LO",
    )
    if (size := cell(name))
)
_PLAIN = MESSAGE_FONTS[3]
MAX_NUMBER = MICRO_LIMITS.message_number
MAX_TEXT = MICRO_LIMITS.message_text
MAX_REPEAT = MICRO_LIMITS.beeps
# In the simulator, the KOYO fonts have no other characters.
_PRINTABLE = re.compile("[ -~]*")
# The color that EA1-PGM stores. In the simulator, a message has the background of its object.
_BACK_COLOR = 12


@dataclass(frozen=True)
class MicroMessage:
    """A message that a `text_lookup` shows on a C-more Micro while its tag has the `number`.

    `text_color` is a color number, 0 to 127. `font` is one of the KOYO fonts, such as
    ``Font("KOYO16x32LO", 24)``. The background is that of the object, and not of the message. With `beep`,
    the panel beeps `repeat` times when the message appears.

    `write_micro` accepts numbers from 1 to 255, and texts of up to 128 printable ASCII characters. A long text
    goes on in the next line of the object. A text cannot have the value of a tag in it.
    """

    number: int
    text: str
    text_color: int = 0
    font: Font = _PLAIN
    beep: bool = False
    repeat: int = 1


def all_messages(
    messages: Mapping[int, MicroMessage | str] | Iterable[MicroMessage] | None,
) -> dict[int, MicroMessage]:
    """Return *messages*, the argument of `write_micro`, by number."""
    if messages is None:
        return {}
    if isinstance(messages, str):
        raise TypeError(f"messages is {shown(messages)}. Pass a mapping such as {{1: 'Idle'}}.")
    given: Any = messages
    if isinstance(messages, Mapping):
        given = {
            number: MicroMessage(number, message) if isinstance(message, str) else message
            for number, message in given.items()
        }
    return unique_records(given, MicroMessage, lambda message: message.number, "number")


def message_problems(messages: Iterable[MicroMessage]) -> Iterator[str]:
    """Yield a problem for each value that a message of C-more Micro cannot have."""
    for message in messages:
        where = f"Message {shown(message.number)}"
        if not _whole(message.number, 1, MAX_NUMBER):
            yield f"{where}: a C-more Micro shows only the messages 1 to {MAX_NUMBER}."
        if not isinstance(message.text, str):
            yield f"{where}: its text is {shown(message.text)}. Pass a string."
        elif len(message.text) > MAX_TEXT:
            yield (
                f"{where}: its text has {len(message.text)} characters. A C-more Micro shows only the first "
                f"{MAX_TEXT}."
            )
        elif "<!<" in message.text:
            yield f"{where}: pycmore cannot write a value of a tag into a text for C-more Micro."
        elif found := _PRINTABLE.sub("", message.text):
            yield (
                f"{where}: its text has {shown(found[0])}. The fonts for a message have only the printable "
                "ASCII characters."
            )
        if problem := COLOR.check(message.text_color):
            yield f"{where}: text_color is {shown(message.text_color)}. {problem}"
        if message.font not in MESSAGE_FONTS:
            yield (
                f"{where}: font is {shown(message.font)}. Pass a KOYO font without bold or italic, such as "
                f"{shown(_PLAIN)}."
            )
        if not isinstance(message.beep, bool):
            yield f"{where}: beep is {shown(message.beep)}. Pass True or False."
        if not _whole(message.repeat, 1, MAX_REPEAT):
            yield f"{where}: repeat is {shown(message.repeat)}. Pass 1 to {MAX_REPEAT}."
        elif message.repeat != 1 and message.beep is False:
            yield (
                f"{where}: repeat is {message.repeat} without beep. Pass beep=True too, or leave repeat out."
            )


def _whole(value: object, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def read_messages(
    rows: Iterable[Mapping[str, Any]],
) -> tuple[dict[int, MicroMessage], list[tuple[str | None, str | None, object, str]]]:
    """Return the messages in the *rows* of the table, and what `write_micro` would not write again.

    A message that `write_micro` refuses is in both results, because its number is taken in the project. Each
    item of the second result has the number of a message, the column or None, its value and the reason.
    """
    messages: dict[int, MicroMessage] = {}
    losses: list[tuple[str | None, str | None, object, str]] = []
    for row in rows:
        number, text = row["MsgID"], row["String1"] or ""
        if number is None:
            losses.append((None, "String1", text, "This message has no number."))
            continue
        name = str(number)
        if number in messages:
            why = "Another message has the same number, and messages has that one."
            losses.append((name, "String1", text, why))
            continue
        size, repeat = row["TextSize"] or 0, row["SoundRepeat"]
        beep = bool(row["Sound"])
        message = MicroMessage(
            number,
            text,
            row["TextForeColor"] or 0,
            MESSAGE_FONTS[size] if size in range(len(MESSAGE_FONTS)) else _PLAIN,
            beep,
            # Without a beep, the number of beeps means nothing.
            repeat if beep and repeat is not None else 1,
        )
        messages[number] = message
        for problem in message_problems([message]):
            reason = problem.partition(": ")[2]
            losses.append((name, None, None, f"write_micro refuses this message: {reason}"))
        if size not in range(len(MESSAGE_FONTS)):
            losses.append((name, "TextSize", size, f"The message has {_PLAIN.name} instead."))
        for column in ("TextForeBlink", "TextBackBlink", "Log", "SoundFile", *_STRINGS[1:]):
            if row[column]:
                losses.append((name, column, row[column], "write_micro does not write it."))
    return messages, losses


def add_messages(section: bytes, messages: Iterable[MicroMessage]) -> bytes:
    """Return *section*, the one with the database of the blank project, with *messages* added."""
    messages = list(messages)
    if not messages:
        return section
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        mdb = Path(folder) / "messages.mdb"
        mdb.write_bytes(section[_DATABASE_HEAD:])
        database = JetDatabase(mdb)
        database.write([insert("Message", _row(message)).statement() for message in messages])
        stored, losses = read_messages(database.query(_QUERIES["Message"]).dicts())
        if losses or stored != {message.number: message for message in messages}:
            raise JetError(f"The database holds the messages {stored!r} after the write.")
        return section[:_DATABASE_HEAD] + mdb.read_bytes()


def _row(message: MicroMessage) -> dict[str, Any]:
    """Return the row of *message*, with the values that EA1-PGM stores in the other columns."""
    texts = (message.text, *("",) * (LANGUAGE_COUNT - 1))
    return {
        "MsgID": _p("SmallInt", message.number),
        "TextForeColor": _p("Integer", message.text_color),
        "TextForeBlink": _p("Boolean", False),
        "TextBackColor": _p("Integer", _BACK_COLOR),
        "TextBackBlink": _p("Boolean", False),
        "TextFontID": _p("SmallInt", 0),
        "TextSize": _p("SmallInt", MESSAGE_FONTS.index(message.font)),
        "Log": _p("Boolean", False),
        "LogWriteTo": _p("UnsignedTinyInt", 0),
        "Sound": _p("Boolean", message.beep),
        "SoundFile": _p("VarWChar", ""),
        "SoundRepeat": _p("UnsignedTinyInt", message.repeat if message.beep else 1),
        **{column: _p("LongVarWChar", text) for column, text in zip(_STRINGS, texts, strict=True)},
    }
