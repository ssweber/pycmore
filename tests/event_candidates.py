"""Events for the live round trip of the Event Manager Simple layout (issue #16)."""

from __future__ import annotations

from pycmore import AlarmAction, Color, Event, TagTrigger
from pycmore.events import LANGUAGES


def build_candidate_events() -> list[Event]:
    """Return events for a live round trip, built from dataclasses and not from a fixture.

    Import needs every `tag_name` to exist in the project. The tags are those of
    `fixture.cmpv`: `Bit "Q"` and `Timer Done` (Discrete), `Speed SP` (S16) and `Total Count`
    (S32). Every event has its Alarm action checked, because C-more refuses an event with no
    checked action (GUI-033). Whether Import accepts an event whose only action is an
    unchecked Alarm action is not known yet.

    The events hold cases that no fixture holds: text of 256 characters in every language,
    unicode, commas, quotes, semicolons and a double space in names and texts, an empty
    optional text, all flag values, extreme colors and ranges, and a large event number.

    C-more's limits are not known. The 256 characters come from the asterisks of the
    `_DO NOT MODIFY THIS ROW_` row. The limits on the event number, the name, the range
    values and the state values are open. So is a decimal range on a Floating PT 32 tag, which
    `TagTrigger` cannot hold. The live round trip finds them.
    """
    long_texts = tuple(chr(ord("A") + i) * 256 for i in range(LANGUAGES))
    return [
        Event(
            number=1,
            name='Comma, "quote"; and  double space',
            trigger=TagTrigger('Bit "Q"', "D", "ON"),
            alarm=AlarmAction(
                texts=('Text, with "quotes"', "Größe außerhalb", "", "", "", "", "", "", ""),
                require_confirmation=True,
                text_color=Color(255, 0, 0),
                back_color=Color(255, 255, 0),
                text_blink=True,
            ),
        ),
        Event(
            number=2,
            name="Ünïcödé 温度 событие",
            trigger=TagTrigger("Speed SP", "S16", "Outside", -32768, 32767),
            alarm=AlarmAction(
                texts=("温度が高い", "Температура", "Température", "", "", "", "", "", "ñ"),
                show_in_list=False,
                save_to_sd=True,
                show_banner=False,
                text_color=Color(0, 127, 255),
                back_color=Color(0, 255, 0),
                back_blink=True,
            ),
        ),
        Event(
            number=3,
            name="N" * 64,
            trigger=TagTrigger("Total Count", "S32", "Range", -2147483648, 2147483647),
            alarm=AlarmAction(texts=long_texts, text_blink=True, back_blink=True),
        ),
        Event(
            number=4,
            name="",
            trigger=TagTrigger("Timer Done", "D", "OFF"),
            alarm=AlarmAction(
                show_in_list=False,
                text_color=Color(255, 255, 255),
                back_color=Color(0, 0, 0),
            ),
        ),
        Event(
            number=1000,
            name="Last",
            trigger=TagTrigger('Bit "Q"', "D", "ON", 0, 4294967295),
            alarm=AlarmAction(texts=("x",) + ("",) * (LANGUAGES - 1)),
        ),
    ]
