"""Test that a name is one tag on a panel and in its file, and that an address is one tag."""

from __future__ import annotations

import sys
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Device, Tag, TagDataType
from pycmore.ea9 import project
from pycmore.ea9._blocks import LayoutWarning
from pycmore.ea9._schema import DISCRETE, TagRef
from pycmore.ea9._warned import near
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    bar,
    button,
    gauge,
    lamp,
    numeric_display,
    numeric_entry,
    panel,
    popup,
    screen,
    screen_button,
    slider,
    text_display,
    valve,
    write_ea9,
    write_micro,
)

from .ea9_reports import warns, whole_texts

T = TagDataType
PLC = Device("click")
RUN = PLC.tag("Run", "C1")
GO = PLC.tag("Go", "C5")
SPEED = PLC.tag("Speed", "DS1")
NAME = replace(PLC.tag("Name", "TXT1"), data_count=8)


def _panel(*calls: Any, tags: Any = None) -> Any:
    """Return a panel whose screen has the objects of *calls*."""
    with panel(PANEL_7IN, tags=tags) as hmi, screen(1, "Main"):
        for call in calls:
            call()
    return hmi


def _errors(*calls: Any, tags: Any = None) -> str:
    with pytest.raises(LayoutError) as caught:
        _panel(*calls, tags=tags)
    (error,) = caught.value.problems
    return error


@pytest.fixture
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Return a function that writes a project, and returns the tags of the file by name."""
    found: list[Any] = []

    def add_tags(section: Any, plan: Any, *_: Any, **__: Any) -> Any:
        found.append(plan.tags)
        return section

    # Jet, which writes the tags, runs only on Windows.
    monkeypatch.setattr(project, "_add_tags", add_tags)

    def write(hmi: Any, tags: Any = None) -> Any:
        write_ea9(tmp_path / "a.eap9", hmi, tags)
        return found.pop()

    return write


# A name is one tag


@pytest.mark.parametrize(
    ("other", "words"),
    [
        (replace(SPEED, address="DS2"), "address 'DS2'"),
        (replace(SPEED, device=Device("click", "B")), 'device Device("click", "B")'),
        (replace(SPEED, data_type=T.UNSIGNED_INT_16), "data_type 'Unsigned_int_16'"),
        (replace(SPEED, retentive=not SPEED.retentive), "retentive"),
        (replace(NAME, tag_name="Speed", data_count=9), "data_count 9"),
    ],
    ids=["address", "device", "type", "retentive", "text length"],
)
def test_another_tag_with_the_name_of_a_known_one_is_an_error(other: Tag, words: str) -> None:
    def show(tag: Tag) -> Any:
        add = text_display if tag.data_type == T.ASCII_STRING else numeric_display
        return lambda: add("S", tag=tag)

    first = replace(NAME, tag_name="Speed") if other.data_count == 9 else SPEED
    listed = _errors(show(other), tags=[first])
    assert "Two different tags have the name 'Speed'. The one of this call has" in listed
    assert words in listed and "The one of panel(tags=...) has" in listed

    # The other one can be from a call before.
    called = _errors(show(first), show(other))
    assert words in called
    assert f"The one of {'text' if first is not SPEED else 'numeric'}_display() at " in called


def test_two_different_tags_in_one_call_are_an_error() -> None:
    def fill() -> None:
        lamp("L", tag=RUN, visible=replace(RUN, address="C2"))

    assert "Two different tags have the name 'Run'." in _errors(fill)


ONE = Device("click", ip="192.0.2.10")
TWO = Device("click", ip="192.0.2.20")


def test_one_name_on_two_machines_is_an_error() -> None:
    """Both buttons would run the first machine."""
    one, two = (plc.tag("Run", "C1") for plc in (ONE, TWO))
    show = [lambda tag=tag: button("Run", tag=tag) for tag in (one, two)]
    for error in (_errors(*show), _errors(show[1], tags=[one])):
        assert f"The one of this call has device {TWO}." in error
        assert f"has device {ONE}." in error


def test_a_tag_without_an_address_does_not_hide_two_machines() -> None:
    bare, one, two = (plc.tag("Run", "C1") for plc in (PLC, ONE, TWO))
    show = [lambda tag=tag: lamp("Run", tag=tag) for tag in (one, two)]
    # The tag of panel(tags=...) has no address, so the message names the call that has one.
    error = _errors(*show, tags=[bare])
    assert "The one of lamp() at " in error and f" has device {ONE}." in error
    hmi = _panel(show[0], tags=[bare])
    assert hmi.tags["Run"].device == ONE


def test_two_panels_with_one_name_on_two_machines_are_an_error(files: Any) -> None:
    hmis = []
    for number, plc in enumerate((PLC, ONE, TWO), 1):
        with panel(PANEL_7IN) as hmi, screen(number, f"Main {number}"):
            lamp("Run", tag=plc.tag("Run", "C1"))
        hmis.append(hmi)
    first, second, third = (hmi.screens for hmi in hmis)
    assert files([*first, *second], [RUN]) == {"Run": RUN}
    with pytest.raises(ValueError, match="Two different tags have the name 'Run'"):
        files([*first, *second, *third], [RUN])


def test_the_same_tag_can_be_there_twice() -> None:
    again = replace(RUN, address="C001")
    hmi = _panel(lambda: lamp("A", tag=RUN), lambda: lamp("B", tag=again), tags=[RUN])
    assert hmi.tags == {"Run": RUN}


def test_a_panel_has_the_tags_that_its_objects_got(files: Any) -> None:
    def fill() -> None:
        lamp("A", tag=RUN)
        lamp("B", tag="Run")

    assert _panel(fill).tags == {"Run": RUN}
    hmi = _panel(fill, tags=[SPEED])
    assert hmi.tags == {"Speed": SPEED, "Run": RUN}
    assert set(files(hmi)) == {"Speed", "Run"}


# The tags= of a writer


def test_the_tags_of_a_writer_can_have_other_addresses(files: Any) -> None:
    second = replace(RUN, address="C9")
    for hmi in (
        _panel(lambda: lamp("A", tag="Run")),
        _panel(lambda: lamp("A", tag="Run"), tags=[RUN]),
        _panel(lambda: lamp("A", tag=RUN)),
    ):
        assert files(hmi, [second])["Run"].address == "C9"


def test_a_tag_of_a_call_stays_beside_the_tags_of_a_writer(files: Any) -> None:
    hmi = _panel(lambda: lamp("A", tag=RUN), lambda: numeric_display("S", tag="Speed"))
    assert set(files(hmi, [SPEED])) == {"Run", "Speed"}


@pytest.mark.parametrize("meter", [bar, gauge, slider])
@pytest.mark.parametrize("tag", ["Speed", SPEED], ids=["by name", "as a tag"])
def test_a_meter_and_a_number_can_show_one_tag_of_a_plc(files: Any, meter: Any, tag: Any) -> None:
    hmi = _panel(
        lambda: meter("Speed", tag=tag, limits=(0, 100)),
        lambda: numeric_display("Speed", tag=tag),
        tags=[SPEED],
    )
    assert files(hmi)["Speed"] == SPEED


def test_the_tags_of_a_writer_need_each_listed_tag_of_a_screen(files: Any) -> None:
    for tag in ("Run", RUN):
        hmi = _panel(lambda tag=tag: button("A", tag=tag), tags=[RUN, SPEED])
        with pytest.raises(
            ValueError, match=r"\.py:[0-9]+.*'Run'\. There is no tag with that name"
        ):
            files(hmi, [replace(SPEED, address="DS9")])


@pytest.mark.parametrize("writer", [write_ea9, write_micro])
@pytest.mark.parametrize("listed", [False, True], ids=["in the call", "in the list"])
def test_two_panels_in_one_file_have_one_tag_for_a_name(
    tmp_path: Path, writer: Any, listed: bool
) -> None:
    if writer is write_micro and sys.platform != "win32":
        pytest.skip("Only Windows has Jet.")
    size = PANEL_7IN if writer is write_ea9 else PANEL_EA3_4IN
    other = replace(RUN, address="C2")

    def make(number: int, tag: Tag) -> Any:
        with panel(size, tags=[tag] if listed else None) as hmi:
            with screen(number, f"Screen {number}"):
                lamp(f"Lamp {number}", tag="Run")
            with screen(number + 10, f"Screen {number + 10}"):
                lamp("Other", tag=tag)
        return hmi

    a, b, same = make(1, RUN), make(2, other), make(3, RUN)
    path = tmp_path / ("a.eap9" if writer is write_ea9 else "a.mgp")
    # The first screen of each panel names the tag before the panel gets it.
    for tags in (a.tags | b.tags, [replace(RUN, address="C9")]):
        with pytest.raises(ValueError, match="Two different tags have the name") as caught:
            writer(path, [a.screens[0], b.screens[0]], tags)
        (error,) = str(caught.value).splitlines()
        assert "the name 'Run'. The one of lamp \"Lamp 2\" (Run) at " in error
        assert "has address 'C2'. The one of lamp \"Lamp 1\" (Run) at " in error
        assert "has address 'C1'." in error
    if sys.platform == "win32":
        # Both panels agree, so the writer can give the tag another address.
        writer(path, [*a.screens, *same.screens], [replace(RUN, address="C9")])


@pytest.mark.parametrize(
    ("add", "first", "second"),
    [
        (lambda: numeric_display("S", tag="Speed"), SPEED, replace(SPEED, data_type=T.BCD_INT_16)),
        (lambda: text_display("N", tag="Name"), NAME, replace(NAME, data_count=9)),
        (lambda: lamp("L", tag="Go", visible="Run"), RUN, PLC.tag("Run", "DS1")),
    ],
    ids=["type", "text length", "condition"],
)
def test_the_tags_of_a_writer_have_the_type_that_the_panel_used(
    files: Any, add: Any, first: Tag, second: Tag
) -> None:
    others = [PLC.tag("Go", "C5")]
    hmi = _panel(add, tags=[first, *others])
    assert files(hmi, [replace(first, address=first.address[:-1] + "3"), *others])
    with pytest.raises(ValueError, match=r"tests.test_ea9_tags\.py:[0-9]+.*Use the same type"):
        files(hmi, [second, *others])


# An address is one tag


@pytest.mark.parametrize("late", [False, True], ids=["panel", "writer"])
def test_two_names_with_one_address_get_one_warning(files: Any, late: bool) -> None:
    stop = replace(PLC.tag("Stop", "C1"), address="C001")
    free = PLC.tag("Stop", "C2")

    def make() -> Any:
        return _panel(
            lambda: button("Start", tag="Run"),
            lambda: button("Stop", tag="Stop"),
            lambda: lamp("Stopped", tag="Stop"),
            tags=[RUN, free if late else stop],
        )

    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        hmi = make()
        assert len(said) == (0 if late else 1)
        files(hmi, [RUN, stop])
    (warning,) = said
    assert warning.category is LayoutWarning
    assert warning.filename.endswith(f"() at {near(__file__)}")
    (text,) = whole_texts(said)
    assert text.startswith("The tags 'Run' and 'Stop' have the same address, C001 of DEV001.")
    assert 'button "Start" (Run) at ' in text and 'button "Stop" (Stop) at ' in text


def test_a_writer_gives_each_warning_about_an_address_that_no_panel_gave(files: Any) -> None:
    stop = PLC.tag("Stop", "C1")

    def said(screens: Any, tags: Any) -> list[str]:
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            files(screens, tags)
        return whole_texts(found)

    # Two panels in one file.
    with panel(PANEL_7IN) as a, screen(1, "One"):
        lamp("A", tag=RUN)
    with panel(PANEL_7IN) as b, screen(2, "Two"):
        lamp("B", tag=stop)
    (text,) = said([*a.screens, *b.screens], a.tags | b.tags)
    assert "The tags 'Run' and 'Stop' have the same address" in text

    # An object that got another tag after the block.
    hmi = _panel(lambda: lamp("A", tag="Run"), lambda: lamp("B", tag="Go"), tags=[RUN, stop, GO])
    (page,) = hmi.screens
    changed = tuple(
        replace(obj, tag="Stop") if getattr(obj, "tag", None) == "Go" else obj
        for obj in page.objects
    )
    (text,) = said([replace(page, objects=changed)], hmi.tags)
    assert "The tags 'Run' and 'Stop' have the same address" in text

    # The panel gave this warning, so the writer does not, also if it gets the screens alone.
    with warns("'Run' and 'Stop' have the same address"):
        hmi = _panel(lambda: lamp("A", tag=RUN), lambda: lamp("B", tag=stop))
    assert said(hmi, None) == said(hmi.screens, hmi.tags) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has Jet.")
def test_write_micro_warns_about_an_address_too(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"):
        lamp("A", tag="Run")
        lamp("B", tag="Other")
    with warns("'Run' and 'Other' have the same address") as said:
        write_micro(tmp_path / "a.mgp", hmi, [RUN, PLC.tag("Other", "C1")])
    assert [each.filename for each in said] == [f"write_micro() at {near(__file__)}"]


@pytest.mark.parametrize(
    "tags",
    [
        # Not in use on a screen.
        [RUN, PLC.tag("Other", "C1")],
        # Another device.
        [RUN, Device("click", "B").tag("Used", "C1")],
        # A text that has a part of another one.
        [NAME, replace(NAME, tag_name="Used", address="TXT5")],
        # Internal tags have no address.
        [Tag("Run", T.DISCRETE), Tag("Used", T.DISCRETE)],
    ],
    ids=["unused", "device", "part of a text", "internal"],
)
def test_other_tags_get_no_warning_about_an_address(tags: list[Tag]) -> None:
    used = [tag for tag in tags if tag.tag_name != "Other"]
    add = text_display if used[0].data_type == T.ASCII_STRING else lamp
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _panel(*(lambda tag=tag: add("L", tag=tag.tag_name) for tag in used), tags=tags)


def test_the_two_switches_of_a_valve_have_two_addresses(files: Any) -> None:
    def fill() -> None:
        valve("V1", opened="Opened", closed="Closed")

    tags = [PLC.tag("Opened", "X001"), PLC.tag("Closed", "X001")]
    words = "opened is 'Opened' and closed is 'Closed', and both have the address X001 of DEV001."
    assert words in _errors(fill, tags=tags)
    with pytest.raises(ValueError, match=words):
        files(_panel(fill), tags)


# A read-only address. `tests/test_ea9_feel.py` tests each function.


def test_a_type_must_say_whether_it_writes_its_tag() -> None:
    rule: Any = TagRef
    with pytest.raises(TypeError, match="writes"):
        rule(DISCRETE, needed=True)


def test_the_notification_tag_has_no_read_only_address() -> None:
    settings: Any = {
        "notification.enabled": True,
        "notification.tag": PLC.tag("Sent", "X002"),
        "notification.handshake_tag": PLC.tag("Seen", "X003"),
    }
    error = _errors(lambda: numeric_entry("N", tag=SPEED, settings=settings))
    assert "'Sent'. The address X002 is read-only in C-more." in error and "Seen" not in error


def test_a_writer_and_a_popup_refuse_a_read_only_address(files: Any) -> None:
    sensor = PLC.tag("In", "X001")
    words = r"tag is 'In'\. The address X001 is read-only in C-more\. Pass another tag\."
    with pytest.raises(ValueError, match=words):
        files(_panel(lambda: button("Go", tag="In")), [sensor])

    with panel(PANEL_7IN) as hmi:
        with screen(1, "Main"):
            screen_button("Open", to=101)
        with popup(101, "Window", tag=sensor):
            lamp("L", tag=RUN)
    with pytest.raises(ValueError, match=words) as caught:
        files(hmi)
    # The button that opens the window and the one that closes it write the tag.
    assert 'screen_button "Open" at ' in str(caught.value)
    assert "the close= button at " in str(caught.value)
