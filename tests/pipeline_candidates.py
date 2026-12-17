"""Write the files of the live pipeline run (issue #17) from dataclasses.

    uv run python -m tests.pipeline_candidates OUT

The pipeline imports five files into a copy of `tests/fixtures/cmore/v9.03/fixture.cmpv`,
in the order of `IMPORTS`: tags, events in the Simple layout, events in the All layout,
messages and Language Edit. Then it saves the project, opens it again and exports each kind
of `EXPECT`. Each `expect_*` file holds what that export must hold for the rows that the
imports added or changed.

The imports reuse the round-trip candidates of issues #11 and #16, with these changes for
`fixture.cmpv`:

- The tag `Cand Bit` has the address X002, because the fixture's `Start PB` has X001.
- The tag file also holds the internal tags of `build_all_tags`, which the All events name.
- The Simple events 1 to 4 become 31 to 34, because the fixture holds events 1 to 4.
- The All event 999 becomes 998, because the Simple candidate holds event 999. The Event
  Manager has one table, so the two imports must not share an event number.

The Language Edit file changes texts that the earlier imports wrote: two alarm texts and two
message texts. It also changes the OnText of two objects on the fixture's screen 1. Each of
its rows holds all nine languages, and Language1 is never empty. It changes no OffText,
because EA-PGM crashed after a file with a row that changed all nine texts of an OffText
(`pipeline_language_offtext`).

Language Edit does not name an alarm by its event number. Key2 of an `<AlarmActionAlarm>`
row is the number of the Alarm action, counted from 1 over the project. In the live runs of
this pipeline, the four alarms of `fixture.cmpv` had the numbers 1 to 4. The alarms that the
event imports added had the numbers 5 to 11, in the order of the events in the Simple file
and then in the All file. Key2 of an `<AlarmActionMsgBox>` row numbers the Message Box
actions in the same way, from 1, with one `Title` row and one `Text` row for each.
`alarm_numbers` and `message_box_rows` hold this numbering.

The exports after the reopen must show the Language Edit texts. So the expected messages and
events are the imported ones with those texts applied (`final_messages`, `final_events`).
The expected Language Edit rows are the alarm text of every imported event, the title and
text of every imported Message Box action, the text of every imported message and the
changed object rows (`final_language`). The expected Simple-layout rows are the events that
have a tag trigger and an Alarm action, each shown with its Alarm action only
(`simple_view`). Event 4 of `fixture_events_simple.XLS` is such a row: the event has an Alarm
and a Sound action, and the Simple export shows only the Alarm action.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from pycmore import (
    LANGUAGES,
    Event,
    Message,
    MessageBoxAction,
    Tag,
    TagTrigger,
    format_events_all_xls,
    format_events_xls,
    format_language_xls,
    format_messages_xls,
    format_tags_csv,
    set_language_text,
)
from pycmore.language import ALARM_SCREEN, MESSAGE_SCREEN, LanguageKey, LanguageRow
from tests import event_all_candidates, event_candidates, message_candidates, tag_candidates
from tests.language_candidates import NUMERIC

#: The Simple events of `build_candidate_events`, renumbered away from the fixture's 1 to 4.
SIMPLE_NUMBERS = {1: 31, 2: 32, 3: 33, 4: 34}
#: The All event of `build_candidate_events_all` that the Simple candidate's 999 would hit.
ALL_NUMBERS = {999: 998}
#: The number of Alarm actions in `fixture.cmpv`, one in each of its events 1 to 4.
FIXTURE_ALARMS = 4
#: Key1 of a Message Box action's rows in Language Edit.
MESSAGE_BOX_SCREEN = "<AlarmActionMsgBox>"


def pipeline_tags() -> list[Tag]:
    """Return the tag candidates and the internal tags that the All events name."""
    tags = [
        replace(tag, address="X002") if tag.tag_name == "Cand Bit" else tag
        for tag in tag_candidates.build_candidate_tags()
    ]
    return tags + event_all_candidates.build_all_tags()


def _renumber(events: list[Event], numbers: dict[int, int]) -> list[Event]:
    return [replace(event, number=numbers.get(event.number, event.number)) for event in events]


def pipeline_events_simple() -> list[Event]:
    """Return the Simple events, numbered 31 to 34 and 999."""
    return _renumber(event_candidates.build_candidate_events(), SIMPLE_NUMBERS)


def pipeline_events_all() -> list[Event]:
    """Return the All events, numbered 101 to 124 and 998."""
    return _renumber(event_all_candidates.build_candidate_events_all(), ALL_NUMBERS)


def pipeline_messages() -> list[Message]:
    """Return the message candidates, numbered 20 to 26 and 255."""
    return message_candidates.build_candidate_messages()


def _row(screen: str, name: str, prop: str, *texts: str) -> LanguageRow:
    return LanguageRow(LanguageKey(screen, name, prop), (*texts, *[""] * (LANGUAGES - len(texts))))


def _imported_events() -> list[Event]:
    """Return the imported events in the order that the imports added them."""
    return pipeline_events_simple() + pipeline_events_all()


def alarm_numbers() -> dict[int, str]:
    """Return the Key2 of each imported event's alarm in Language Edit, by event number."""
    with_alarm = [event.number for event in _imported_events() if event.alarm is not None]
    return {number: str(FIXTURE_ALARMS + i) for i, number in enumerate(with_alarm, start=1)}


def message_box_rows() -> list[LanguageRow]:
    """Return the Language Edit rows of the imported Message Box actions."""
    boxes = [
        action
        for event in _imported_events()
        for action in event.actions
        if isinstance(action, MessageBoxAction)
    ]
    rows = []
    for number, box in enumerate(boxes, start=1):
        rows.append(_row(MESSAGE_BOX_SCREEN, str(number), "Title", *box.titles))
        rows.append(_row(MESSAGE_BOX_SCREEN, str(number), "Text", *box.texts))
    return rows


_NINE = tuple(f"Sprache {n}" for n in range(2, LANGUAGES + 1))
#: The alarm texts that the Language Edit file sets, by event number. Event 31 is a Simple
#: event and event 101 an All event.
ALARM_TEXTS: dict[int, tuple[str, ...]] = {
    31: ('Pipeline alarm, "31"', *_NINE),
    101: ("Pipeline alarm 101", "Größe 101", *_NINE[1:]),
}
#: The message texts that the Language Edit file sets, by message number.
MESSAGE_TEXTS: dict[int, tuple[str, ...]] = {
    20: ("Pipeline message; 20", *_NINE),
    24: (f"Pipeline {NUMERIC} 24", "Nur zwei"),
}


def pipeline_language() -> list[LanguageRow]:
    """Return the Language Edit rows, which change texts that the earlier imports wrote.

    They set `ALARM_TEXTS` and `MESSAGE_TEXTS`, and two texts of `PB_Fan` and `Lamp_Run`,
    which are objects on screen 1 of `fixture.cmpv`.
    """
    alarms = alarm_numbers()
    return [
        *[_row(ALARM_SCREEN, alarms[n], "Text", *texts) for n, texts in ALARM_TEXTS.items()],
        *[_row(MESSAGE_SCREEN, str(n), "Text", *texts) for n, texts in MESSAGE_TEXTS.items()],
        _row("Screen 1", "PB_Fan", "OnText", "Fan on", "Lüfter ein", *_NINE[1:]),
        _row("Screen 1", "Lamp_Run", "OnText", "Lamp on", "Lampe an", *_NINE[1:]),
    ]


def pipeline_language_offtext() -> list[LanguageRow]:
    """Return `pipeline_language` and a row that changes all nine texts of `Lamp_Run`'s OffText.

    In the live pipeline runs with this file, C-more imported every row with no import log.
    Then EA-PGM crashed a few steps later, while the runner exported the Tag Name Database or
    the Event Manager. No run exported Language Edit after the import, so no run shows
    whether C-more applied the change.
    """
    offtext = _row("Screen 1", "Lamp_Run", "OffText", "Lamp off", "Lampe aus", *_NINE[1:])
    return [*pipeline_language(), offtext]


def _apply(records: list, changes: dict[int, tuple[str, ...]]) -> list:
    """Return *records* with the texts of *changes* in all nine languages.

    The Language Edit import replaces all nine texts of each row that it imports.
    """
    for language in range(1, LANGUAGES + 1):
        texts = {n: (*row, *[""] * LANGUAGES)[language - 1] for n, row in changes.items()}
        records = list(set_language_text(records, language, texts).values())
    return records


def final_messages() -> list[Message]:
    """Return the messages as the Message Database must export them after the pipeline."""
    return _apply(pipeline_messages(), MESSAGE_TEXTS)


def final_events() -> list[Event]:
    """Return every imported event as the Event Manager must export it after the pipeline."""
    return _apply(_imported_events(), ALARM_TEXTS)


def simple_view(events: list[Event]) -> list[Event]:
    """Return the events that the Simple layout shows, each with its Alarm action only."""
    return [
        replace(event, actions=[event.alarm])
        for event in events
        if isinstance(event.trigger, TagTrigger) and event.alarm is not None
    ]


def final_language() -> list[LanguageRow]:
    """Return the Language Edit rows that the imports added or changed.

    They are the alarm text of each imported event that has an Alarm action, the rows of
    each imported Message Box action, the text of each imported message, and the object
    rows of `pipeline_language`.
    """
    alarms = alarm_numbers()
    alarm_rows = [
        _row(ALARM_SCREEN, alarms[event.number], "Text", *event.alarm.texts)
        for event in final_events()
        if event.alarm is not None
    ]
    messages = [
        _row(MESSAGE_SCREEN, str(message.number), "Text", *message.texts)
        for message in final_messages()
    ]
    objects = [row for row in pipeline_language() if row.kind == "object"]
    return alarm_rows + message_box_rows() + messages + objects


#: The imports, in order: the runner kind and the file name.
IMPORTS: list[tuple[str, str]] = [
    ("tags", "tags.csv"),
    ("events-simple", "events_simple.xls"),
    ("events-all", "events_all.xls"),
    ("messages", "messages.xls"),
    ("language", "language.xls"),
]
#: The exports that the pipeline checks: the runner kind and the file of expected rows.
EXPECT: list[tuple[str, str]] = [
    ("tags", "expect_tags.csv"),
    ("events-simple", "expect_events_simple.xls"),
    ("events-all", "expect_events_all.xls"),
    ("messages", "expect_messages.xls"),
    ("language", "expect_language.xls"),
]

FILES: dict[str, Callable[[], bytes]] = {
    "tags.csv": lambda: format_tags_csv(pipeline_tags()).encode("cp1252"),
    "events_simple.xls": lambda: format_events_xls(pipeline_events_simple()),
    "events_all.xls": lambda: format_events_all_xls(pipeline_events_all()),
    "messages.xls": lambda: format_messages_xls(pipeline_messages()),
    "language.xls": lambda: format_language_xls(pipeline_language()),
    "language_offtext.xls": lambda: format_language_xls(pipeline_language_offtext()),
    "expect_tags.csv": lambda: format_tags_csv(pipeline_tags()).encode("cp1252"),
    "expect_events_simple.xls": lambda: format_events_xls(simple_view(final_events())),
    "expect_events_all.xls": lambda: format_events_all_xls(final_events()),
    "expect_messages.xls": lambda: format_messages_xls(final_messages()),
    # `LanguageRow.kind` returns "object" for a Message Box row, so the writer refuses its
    # empty Language1 unless allow_empty_object_text=True (issue #44). C-more exported such
    # a row for a Message Box action with no title.
    "expect_language.xls": lambda: format_language_xls(
        final_language(), allow_empty_object_text=True
    ),
}


def write_files(out: Path) -> list[Path]:
    """Write every file of `FILES` to the folder *out* and return their paths."""
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, build in FILES.items():
        path = out / name
        path.write_bytes(build())
        paths.append(path)
    return paths


if __name__ == "__main__":
    for written in write_files(Path(sys.argv[1])):
        print(written)
