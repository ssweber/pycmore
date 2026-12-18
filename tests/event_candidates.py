"""Events for the live round trip of the Event Manager Simple layout (issue #16)."""

from __future__ import annotations

from dataclasses import replace

from pycmore import LANGUAGE_COUNT, AlarmAction, Color, Event, TagTrigger


def build_candidate_events() -> list[Event]:
    """Return events for a live round trip, built from dataclasses and not from a fixture.

    Import needs every `tag_name` to exist in the project. The tags are those of
    `fixture.cmpv`: `Bit "Q"` and `Timer Done` (Discrete), `Speed SP` (S16) and `Total Count`
    (S32). Every event has its Alarm action checked, because C-more refuses an event with no
    checked action (GUI-033). Whether Import accepts an event whose only action is an
    unchecked Alarm action is not known yet.

    The events hold cases that no fixture holds: text of 64 characters (C-more's limit) in
    every language, unicode, commas, quotes, semicolons and a double space in names and
    texts, an empty optional text, all flag values, extreme colors and ranges, a name of 40
    characters (the limit) and event 999 (the largest number).

    `build_limit_events` holds the limits that C-more showed in live runs. The limits on the
    range values and the state values are open. `event_all_candidates` holds a decimal range
    on a Floating PT 32 tag.
    """
    long_texts = tuple(chr(ord("A") + i) * 64 for i in range(LANGUAGE_COUNT))
    return [
        Event(
            number=1,
            name='Comma, "quote"; and  double space',
            trigger=TagTrigger('Bit "Q"', "D", "ON"),
            actions=[
                AlarmAction(
                    texts=('Text, with "quotes"', "Größe außerhalb", "", "", "", "", "", "", ""),
                    require_confirmation=True,
                    text_color=Color(255, 0, 0),
                    back_color=Color(255, 255, 0),
                    text_blink=True,
                )
            ],
        ),
        Event(
            number=2,
            name="Ünïcödé 温度 событие",
            trigger=TagTrigger("Speed SP", "S16", "Outside", -32768, 32767),
            actions=[
                AlarmAction(
                    texts=("温度が高い", "Температура", "Température", "", "", "", "", "", "ñ"),
                    show_in_list=False,
                    save_to_sd=True,
                    show_banner=False,
                    text_color=Color(0, 127, 255),
                    back_color=Color(0, 255, 0),
                    back_blink=True,
                )
            ],
        ),
        Event(
            number=3,
            name="N" * 40,
            trigger=TagTrigger("Total Count", "S32", "Range", -2147483648, 2147483647),
            actions=[AlarmAction(texts=long_texts, text_blink=True, back_blink=True)],
        ),
        Event(
            number=4,
            name="",
            trigger=TagTrigger("Timer Done", "D", "OFF"),
            actions=[
                AlarmAction(
                    show_in_list=False,
                    text_color=Color(255, 255, 255),
                    back_color=Color(0, 0, 0),
                )
            ],
        ),
        Event(
            number=999,
            name="Last",
            trigger=TagTrigger('Bit "Q"', "D", "ON", 0, 4294967295),
            actions=[AlarmAction(texts=("x",) + ("",) * (LANGUAGE_COUNT - 1))],
        ),
    ]


def _probe(number: int, name: str, tag: str = 'Bit "Q"') -> Event:
    return Event(
        number=number,
        name=name,
        trigger=TagTrigger(tag, "D", "ON"),
        actions=[AlarmAction(texts=(f"Probe {number}",) + ("",) * (LANGUAGE_COUNT - 1))],
    )


def build_limit_events() -> list[Event]:
    """Return events at and one past the limits that C-more showed in live runs.

    An event name holds up to 40 characters, an alarm text up to 64 in each language, and
    the event number runs up to 999. Events 10 to 15 hold each limit and one past it. C-more
    refused the cases past the name and text limits with a row in its import log. It dropped
    event 1000 without one.
    """

    def alarm(number: int, texts: tuple[str, ...]) -> Event:
        return replace(_probe(number, f"Text {number}"), actions=[AlarmAction(texts=texts)])

    return [
        _probe(10, "a" * 40),
        _probe(11, "b" * 41),
        alarm(12, ("c" * 64,)),
        alarm(13, ("d" * 65,)),
        alarm(14, ("x", "e" * 64)),
        alarm(15, ("x", "f" * 65)),
        _probe(999, "Number 999"),
        _probe(1000, "Number 1000"),
    ]


def build_missing_tag_events() -> list[Event]:
    """Return event 30, whose trigger names a tag that no project holds, and event 31."""
    return [_probe(30, "Missing tag", "No such tag"), _probe(31, "Next")]


def format_duplicate_events() -> bytes:
    """Return a Simple-layout file that holds event 40 twice, with two names.

    `format_events_xls` refuses a duplicate number, so this function builds the rows with
    the module's private row builder.
    """
    from pycmore._xls import build_xls
    from pycmore.events import SHEET, _rows

    return build_xls(SHEET, _rows([_probe(40, "First 40"), _probe(40, "Second 40")]))


def build_overwrite_events() -> tuple[list[Event], list[Event]]:
    """Return events 50 and 51, and the same numbers with other names and texts.

    A round trip imports the first list with ``--pre`` and the second list as its candidate,
    with Overwrite off, to see what C-more does with an event number that the project holds.
    """
    return [_probe(50, "Old 50"), _probe(51, "Old 51")], [
        _probe(50, "New 50"),
        _probe(52, "New 52"),
    ]
