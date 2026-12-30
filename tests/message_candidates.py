"""Message Database candidates for the live round trip (issue #16), built from dataclasses.

The live runs import the messages into copies of the base projects, after the tags of
`build_project_tags`, because an embedded value names a tag. No candidate reuses the numbers
of the messages of `fixture.cmpv` (5, 8 and 12). Message 21 names the sound
`1-SpeakerTest.wav<1>`, which the base projects lack; C-more imported it and exported the
same name.
"""

from __future__ import annotations

from dataclasses import replace

from pycmore import LANGUAGE_COUNT, Color
from pycmore.messages import Message

_FIRST_FREE = 20


def build_candidate_messages() -> list[Message]:
    """Return messages with cases that no fixture holds.

    The cases are unicode, commas, quotes, semicolons and a double space in a text, a text of
    200 characters (C-more's limit) in every language, embedded values that sit at the start,
    the middle and the end of a text, and a text with only an embedded value. The colors
    include transparent black and white. The flags take every value, and the sound is a
    file, a built-in sound, a loop and none. Message 255 has the text size 200.

    `build_limit_messages` and `build_range_messages` hold the limits that C-more showed in live runs.
    """
    long_texts = tuple(chr(ord("A") + i) * 200 for i in range(LANGUAGE_COUNT))
    numeric = (
        '<!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal, '
        "Justify=Leading Spaces, Use 1000 Separator=TRUE, "
        'Left Format="", Right Format="", Auto Check=FALSE, Total Digits=5, Fractional Digits=0)!>'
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
        Message(number=26, texts=("x",) + ("",) * (LANGUAGE_COUNT - 1), text_size=1),
        Message(number=255, texts=("Last",) + ("",) * (LANGUAGE_COUNT - 1), text_size=200),
    ]


def build_max_messages() -> list[Message]:
    """Return 255 messages, the most that one Message Display object shows.

    The numbers run from 20 to 274, so the candidate holds more messages than the largest
    number that the first candidate uses. C-more imported all 255 in one file.
    """
    count = 255
    return [
        Message(
            number=_FIRST_FREE + i,
            texts=(f"Message {_FIRST_FREE + i}",) + ("",) * (LANGUAGE_COUNT - 1),
            text_color=Color(i, 255 - i, i // 2),
            back_color=Color(255 - i, i, 128),
            text_blink=bool(i % 2),
            back_blink=bool(i % 3 == 0),
            log=bool(i % 5 == 0),
        )
        for i in range(count)
    ]


def build_jet_messages() -> list[Message]:
    """Return 12 messages whose texts look like numbers, for Jet's type guessing.

    Messages 40 to 48 hold a number-like String1, such as `007` and `1E3`, and ordinary text
    in String2. Messages 49 to 51 hold ordinary text in String1 and a number-like String2. So
    a number-like text sits in the first 8 rows of one column and after them in another.
    """
    from tests.tag_candidates import NUMBER_LIKE

    early = [
        Message(40 + i, texts=(text, f"Text {40 + i}") + ("",) * (LANGUAGE_COUNT - 2))
        for i, text in enumerate(NUMBER_LIKE[:9])
    ]
    late = [
        Message(49 + i, texts=(f"Text {49 + i}", text) + ("",) * (LANGUAGE_COUNT - 2))
        for i, text in enumerate(NUMBER_LIKE[:3])
    ]
    return early + late


def build_limit_messages() -> list[Message]:
    """Return messages at and one past the limits that C-more showed in live runs.

    A text holds up to 200 characters in each language, a Numeric value of the
    `Signed_int_16` tag `Speed SP` up to 5 total digits, and the message number runs up to
    999. Messages 60 to 65, 999 and 1000 hold each limit and one past it.
    """

    def text(number: int, first: str, second: str = "") -> Message:
        return Message(number, texts=(first, second) + ("",) * (LANGUAGE_COUNT - 2))

    def numeric(digits: int) -> str:
        return (
            '<!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal, '
            'Justify=Leading Spaces, Use 1000 Separator=FALSE, Left Format="", '
            f'Right Format="", Auto Check=FALSE, Total Digits={digits}, Fractional Digits=0)!>'
        )

    return [
        text(60, "a" * 200),
        text(61, "b" * 201),
        text(62, "Short", "c" * 200),
        text(63, "Short", "d" * 201),
        text(64, numeric(5)),
        text(65, numeric(6)),
        text(999, "Number 999"),
        text(1000, "Number 1000"),
    ]


def build_range_messages() -> tuple[list[Message], list[Message]]:
    """Return two lists of messages.

    C-more imports every message of the first list. It has the lowest and the highest text size and
    sound repeat count. C-more refuses every message of the second list, whose values are one past
    those limits.
    """

    def messages(first: int, sizes: tuple[int, int], repeats: tuple[int, int]) -> list[Message]:
        made = [
            *(Message(first, ("Range",), text_size=n) for n in sizes),
            *(
                Message(first, ("Range",), sound=on, sound_repeat=n)
                for on in (True, False)
                for n in repeats
            ),
        ]
        return [replace(message, number=first + i) for i, message in enumerate(made)]

    return messages(100, (1, 500), (0, 10)), messages(200, (0, 501), (-1, 11))
