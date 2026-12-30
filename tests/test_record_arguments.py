"""What the functions that accept a list of records do with something else."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

from pycmore import (
    AlarmAction,
    Event,
    LanguageKey,
    LanguageRow,
    Message,
    Tag,
    TagTrigger,
    format_events_all_xls,
    format_events_xls,
    format_language_xls,
    format_messages_xls,
    format_tags_csv,
    set_language_text,
)
from pycmore.screens import (
    PANEL_EA3_4IN,
    MicroAlarm,
    MicroMessage,
    Panel,
    Screen,
    when,
    write_micro,
    write_micro_alarms,
)

BIT = Tag("BIT", "Discrete")
MESSAGE = Message(1, ("Hello",))
EVENT = Event(1, "Event 1", TagTrigger("BIT"), (AlarmAction(texts=("Hello",)),))
ROW = LanguageRow(LanguageKey("Main", "Note", "Text"), ("Hello",))


def _micro(name: str) -> Callable[[Any], object]:
    def write(records: Any) -> object:
        with Panel(PANEL_EA3_4IN) as hmi, Screen(1, "MAIN"):
            pass
        return write_micro("never-written.mgp", hmi, **{name: records})

    return write


FORMATS: dict[str, tuple[Callable[[Any], object], Any]] = {
    "tags": (format_tags_csv, BIT),
    "messages": (format_messages_xls, MESSAGE),
    "events": (format_events_xls, EVENT),
    "all events": (format_events_all_xls, EVENT),
    "language": (format_language_xls, ROW),
    "set_language_text": (lambda records: set_language_text(records, 2, {}), MESSAGE),
}
MICRO: dict[str, tuple[Callable[[Any], object], Any]] = {
    "tags of write_micro": (_micro("tags"), BIT),
    "messages of write_micro": (_micro("messages"), MicroMessage(1, "Hello")),
    "alarms of write_micro": (_micro("alarms"), MicroAlarm("Fault", when(BIT, "==", 1))),
    "write_micro_alarms": (
        lambda records: write_micro_alarms("never-written.mgp", records),
        MicroAlarm("Fault", when(BIT, "==", 1)),
    ),
}


class OnlyGetItem:
    """A collection of the kind that Python can loop over without `__iter__`."""

    def __init__(self, *items: Any) -> None:
        self.items = items

    def __getitem__(self, index: int) -> Any:
        return self.items[index]


@pytest.mark.parametrize("name", [*FORMATS, *MICRO])
def test_a_record_alone_or_a_path_says_what_to_pass(name: str) -> None:
    function, record = (FORMATS | MICRO)[name]
    for wrong in (record, "a.csv", Path("a.csv"), 5):
        with pytest.raises(
            TypeError, match="^Expected a list of .* records, got |Pass a mapping such as "
        ) as error:
            function(wrong)
        assert len(str(error.value)) < 200


@pytest.mark.parametrize("name", FORMATS)
def test_every_kind_of_collection_is_accepted(name: str) -> None:
    function, record = FORMATS[name]
    expected = function([record])
    kinds: tuple[Callable[[Any], Iterable[Any]], ...] = (
        tuple,
        iter,
        lambda one: (each for each in one),
    )
    for kind in kinds:
        assert function(kind([record])) == expected
    assert function({1: record}.values()) == expected
    assert function(OnlyGetItem(record)) == expected
