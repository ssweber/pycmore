"""Message Database candidates for the live round trip (issue #16), built from dataclasses.

Import adds the messages to a copy of `tests/fixtures/cmore/v9.03/fixture.cmpv`. That project
holds messages 5, 8 and 12 and a sound library with `SpeakerTest.wav`, so no candidate reuses
those numbers. An embedded value names a tag of the project.
"""

from __future__ import annotations

from pycmore import Color
from pycmore.messages import MAX_MESSAGES_PER_OBJECT, MESSAGE_LANGUAGES, Message

_FIRST_FREE = 20


def build_candidate_messages() -> list[Message]:
    """Return messages with cases that no fixture holds.

    The cases are unicode, commas, quotes, semicolons and a double space in a text, a text of
    256 characters in every language, embedded values that sit at the start, the middle and
    the end of a text, and a text with only an embedded value. The colors include
    transparent black and white. The flags take every value, and the sound is a file, a
    built-in sound, a loop and none.

    C-more's limits are not known. The 256 characters come from the asterisks of the
    `_DO NOT MODIFY THIS ROW_` row. The limits on a message number, a text size, a sound repeat
    count and an alpha channel are open. So is the behavior of a text that holds only digits,
    and of a text with leading or trailing spaces. The live round trip finds them.
    """
    long_texts = tuple(chr(ord("A") + i) * 256 for i in range(MESSAGE_LANGUAGES))
    numeric = (
        '<!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal, '
        "Justify=Leading Spaces, Use 1000 Separator=TRUE, "
        'Left Format="", Right Format="", Auto Check=FALSE, Total Digits=7, Fractional Digits=0)!>'
    )
    string = '<!<String> (Tag Name="Int Text", ByteSwap=True)!>'
    return [
        Message(
            number=20,
            texts=(
                'Comma, "quote"; and  double space',
                "Größe außerhalb",
                "",
                "",
                "",
                "",
                "",
                "",
                "ñ",
            ),
            text_color=Color(255, 0, 0),
            text_blink=True,
            back_color=Color(255, 255, 0),
            text_size=12,
            log=True,
        ),
        Message(
            number=21,
            texts=("温度が高い", "Температура", "Température", "", "", "", "", "", ""),
            text_color=Color(0, 127, 255),
            back_color=Color(0, 255, 0),
            back_blink=True,
            text_size=48,
            sound=True,
            sound_file="1-SpeakerTest.wav<1>",
            sound_repeat=5,
        ),
        Message(number=22, texts=long_texts, text_blink=True, back_blink=True, text_size=8),
        Message(
            number=23,
            texts=(
                f"Speed {numeric} rpm",
                f"{string} start",
                f"end {string}",
                "",
                "",
                "",
                "",
                "",
                "",
            ),
            sound=True,
            sound_repeat=0,
        ),
        Message(
            number=24,
            texts=(numeric + string, "", "", "", "", "", "", "", ""),
            text_color=Color(255, 255, 255),
            back_color=Color(0, 0, 0),
            log=True,
            sound=True,
            sound_repeat=1,
        ),
        Message(
            number=25,
            texts=("  padded  ", "007", "1E3", "=1+1", "'single", "-2", "TRUE", "", ""),
            text_color=Color(0, 0, 0, 0),
            back_color=Color(255, 255, 255, 0),
        ),
        Message(number=26, texts=("x",) + ("",) * (MESSAGE_LANGUAGES - 1), text_size=1),
        Message(number=255, texts=("Last",) + ("",) * (MESSAGE_LANGUAGES - 1), text_size=200),
    ]


def build_max_messages() -> list[Message]:
    """Return 255 messages, the most that one Message Display object shows.

    The numbers run from 20 to 274, so the candidate holds more messages than the largest
    number that the first candidate uses. Whether C-more accepts a message number above 255 is
    not known. The live round trip finds out.
    """
    count = MAX_MESSAGES_PER_OBJECT
    return [
        Message(
            number=_FIRST_FREE + i,
            texts=(f"Message {_FIRST_FREE + i}",) + ("",) * (MESSAGE_LANGUAGES - 1),
            text_color=Color(i, 255 - i, i // 2),
            back_color=Color(255 - i, i, 128),
            text_blink=bool(i % 2),
            back_blink=bool(i % 3 == 0),
            log=bool(i % 5 == 0),
        )
        for i in range(count)
    ]
