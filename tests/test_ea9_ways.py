"""Test each way on which a part of an old project can reach a file. A file with the parts of two has to be refused.

C-more finds a PLC by its number, so a button for one machine could run the other. The two projects here have the
same PLC and the same tags, as the copies for two machines do. So only the projects themselves differ.

The tests find the ways from the public functions. An argument of a function that adds an object needs no change
here. Each other argument that accepts a tag, a screen or a project fails
`test_each_argument_that_accepts_a_tag_has_a_way` until `WAYS` or `NO_WAY` has it.
"""

from __future__ import annotations

import dataclasses
import inspect
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

import pycmore
from pycmore import screens
from pycmore.ea9 import micro, move, project
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._calls import KINDS
from pycmore.ea9._devices import ProjectDevices
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Each, TagRef
from pycmore.ea9.kinds import FUNCTIONS
from pycmore.ea9.objects import PushButton
from pycmore.live._project import DeviceRow
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    MicroAlarm,
    Panel,
    Popup,
    Screen,
    ScreenProject,
    button,
    lamp,
    read_micro,
    text,
    when,
    write_ea9,
    write_micro,
    write_script,
)
from pycmore.tags import Cells, Device, Origin, Tag, TagDataType, format_tags_csv, write_tags_csv

from .test_ea9_feel import EACH_FORM, _accepted, _add, _good, _tags, _values

pytestmark = pytest.mark.filterwarnings("ignore")

REFUSED = r"are from two old projects, (one\.mgp and two|two\.mgp and one)\.mgp\. .* Write a file for each project"
# A serial CLICK at the station 1. Each of the two projects has one.
ROW = DeviceRow(2, "DEV001", 107, {"Port": 1, "StationNumber": 1})
FILES = [ProjectDevices(where, True, {"DEV001": ROW}) for where in ("one.mgp", "two.mgp")]


def _read(tag: Tag, file: ProjectDevices) -> Tag:
    """Return *tag* as `read_micro` returns it from *file*."""
    tag = replace(tag, address=tag.address or "C1", device=ROW.device())
    return replace(tag, _origin=Origin(tag, Cells("C", "1"), file))


def _bits(second: str) -> list[Tag]:
    """Return the bit `RUN` of the first project, and the bit *second* of the other one."""
    names = zip(("RUN", second), FILES, strict=True)
    return [_read(Tag(name, TagDataType.DISCRETE), file) for name, file in names]


class _Planned(Exception):
    """Ends a writer after it has accepted the parts of the file."""


@pytest.fixture(autouse=True)
def _stop(monkeypatch: pytest.MonkeyPatch) -> None:
    """End each writer when it plans the PLCs, so that no test here needs Jet."""

    def stop(*args: Any, **more: Any) -> None:
        raise _Planned

    monkeypatch.setattr(project, "plan_file", stop)
    monkeypatch.setattr(micro, "plan_file", stop)


def _write(content: Any, tags: Any = None, **more: Any) -> None:
    """Pass the parts to a writer. Raise `ValueError` if it refuses them.

    A writer needs a screen, so an empty *content* becomes a blank one.
    """
    writer, name = (write_micro, "a.mgp") if more else (write_ea9, "a.eap9")
    blank = ea9_objects.Screen(1, "Blank", panel=PANEL_EA3_4IN if more else PANEL_7IN)
    with pytest.raises(_Planned):
        writer(Path(name), content or [blank], tags, **more)


def _refused(content: Any, tags: Any = None, **more: Any) -> None:
    with pytest.raises(ValueError, match=REFUSED):
        _write(content, tags, **more)


# The arguments of the functions that add an object


def _strings(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value}
    items = value.items() if isinstance(value, Mapping) else value
    return set().union(*map(_strings, items)) if isinstance(items, Iterable) else set()


def _with_tags(value: Any, tags: Mapping[str, Tag]) -> Any:
    """Return *value* with the tags of *tags* in place of their names."""
    if isinstance(value, str):
        return tags.get(value, value)
    if isinstance(value, Mapping):
        return {_with_tags(k, tags): _with_tags(v, tags) for k, v in value.items()}
    return (
        type(value)(_with_tags(each, tags) for each in value) if isinstance(value, tuple) else value
    )


def _arguments() -> dict[str, tuple[str, dict[str, Any], str]]:
    """Return a call for each argument that takes a tag: the function, its arguments and that argument."""
    found = {}
    for name, (function, form) in EACH_FORM.items():
        good, taken = _good(function, form), set()
        used = {each for _, each, _ in _add(function, good).used_tags()}
        for parameter in _accepted(function, form):
            if parameter.name == "role":
                continue
            values = good | {parameter.name: _values(function, parameter)[0]}
            if named := used & _strings(values[parameter.name]):
                found[f"{name}-{parameter.name}"] = function, values, parameter.name
                taken |= named
        assert used == taken, f"No argument of {function}() has the tags {used - taken}."
        found[f"{name}-visible"] = function, good | {"visible": "Shown"}, "visible"
    return found


def _more(path: str) -> dict[str, Any]:
    """Return the other settings that the tag at *path* needs. An option that no function has fails below."""
    group, _, last = path.rpartition(".")
    if group == "notification":
        other = "tag" if last == "handshake_tag" else "handshake_tag"
        return {"notification.enabled": True, f"notification.{other}": "Other"}
    if group == "focus":
        return {"focus.enabled": True, "object_style": "no_keypad"}
    if group in ("low_low", "low", "high", "high_high"):
        return {f"{group}.enabled": True, f"{group}.source": "tag"}
    if group:
        return {f"{group}.enabled": True}
    return {f"use_{path}": True} if path in ("display_tag", "decimal_point_tag", "load_tag") else {}


def _settings() -> dict[str, tuple[str, dict[str, Any], str]]:
    """Return a call for each setting that takes a tag and that no argument decides."""
    found = {}
    for function in FUNCTIONS:
        good = _good(function)
        cls = type(_add(function, good))
        for path, prop in KINDS[function].settings(cls).items():
            if any(each.id in cls.MICRO_ONLY for each in prop.props):
                continue  # `_add` builds for a CM5.
            rule = prop.rule.rule if isinstance(prop.rule, Each) else prop.rule
            if not isinstance(rule, TagRef):
                continue
            values = good | {"settings": {path: "Extra", **_more(path)}}
            try:
                used = {name for _, name, _ in _add(function, values).used_tags()}
            except LayoutError as error:
                # A picture that is a StaticBitmap can have no condition.
                if "sets a field that" in str(error) or "drops the condition" in str(error):
                    continue
                raise
            assert "Extra" in used
            found[f"{function}-settings[{path}]"] = function, values, "settings"
    return found


CALLS = _arguments() | _settings()


def test_the_calls_have_each_kind_of_argument() -> None:
    assert set(FUNCTIONS) == {function for function, _, _ in CALLS.values()}
    words = {word for _, _, word in CALLS.values()}
    assert words >= {"tag", "tags", "lamp", "opened", "closed", "values", "values_from", "recipes"}
    settings = {name for name, (_, _, word) in CALLS.items() if word == "settings"}
    assert settings >= {"trend-settings[record_tag]", "gauge-settings[high.tag]"}


@pytest.mark.parametrize("name", CALLS)
def test_each_argument_keeps_the_project_of_its_tag(name: str) -> None:
    function, arguments, word = CALLS[name]
    bare = {
        tag.tag_name: replace(tag, address=f"C{n}", device=ROW.device())
        for n, tag in enumerate(_tags(_add(function, arguments)), 1)
    }
    one, two = ({name: _read(tag, file) for name, tag in bare.items()} for file in FILES)
    add, (_, bit) = KINDS[function].function, _bits("OTHER")
    positional = [
        p.name for p in inspect.signature(add).parameters.values() if p.kind != p.KEYWORD_ONLY
    ]

    def call(tags: Mapping[str, Tag]) -> None:
        values = arguments | {word: _with_tags(arguments[word], tags)}
        first = [values.pop(each) for each in positional if each in values]
        add(*first, **values)

    others = (lambda: call(two), lambda: lamp("Lamp", tag=bit))
    for other in others:
        # On two screens of one panel, in both orders.
        for first, second in ((lambda: call(one), other), (other, lambda: call(one))):
            with pytest.raises(LayoutError, match=REFUSED), Panel(PANEL_7IN):
                for number, title, fill in ((1, "Test", first), (2, "Second", second)):
                    with Screen(number, title, title_bar=False):
                        fill()
        # In two panels. Nobody can see in the last mapping that there were two tags with one name.
        with Panel(PANEL_7IN) as a, Screen(1, "Test", title_bar=False):
            call(one)
        with Panel(PANEL_7IN) as b, Screen(2, "Second", title_bar=False):
            other()
        _refused([*a.screens, *b.screens], a.tags | b.tags)
    # The tags of one project are of one machine.
    with Panel(PANEL_7IN) as hmi:
        for number, title in ((1, "Test"), (2, "Second")):
            with Screen(number, title, title_bar=False):
                call(one)
    _write(hmi)
    _write(hmi.screens, hmi.tags)


# The other arguments


@dataclass
class _File:
    """What a script passes to a writer."""

    screens: list[ea9_objects.Screen]
    tags: dict[str, Tag]
    alarms: tuple[MicroAlarm, ...] = ()


def _panel(number: int, fill: Callable[[], object], tags: Any = None) -> _File:
    with Panel(PANEL_7IN, tags=tags) as hmi, Screen(number, f"Screen {number}"):
        fill()
    return _File(list(hmi.screens), hmi.tags)


def _popup(tag: Tag, number: int) -> _File:
    with Panel(PANEL_7IN) as hmi:
        with Screen(number, f"Screen {number}"):
            text("Text")
        with Popup(100 + number, f"Window {number}", tag=tag, over=number):
            text("Text")
    return _File(list(hmi.screens), hmi.tags)


def _project(tag: Tag, number: int) -> ScreenProject:
    """Return the project of *tag* as `read_micro` does: a button and an alarm have only the name of the tag.

    The project also has the other tag, so both projects have the same names.
    """
    assert tag._origin is not None
    source = tag._origin.project
    obj = PushButton("PB", Rect(10, 60, 90, 50), tag=tag.tag_name)
    alarm = MicroAlarm(f"Fault {number}", when(tag.tag_name, "==", 1), project=source)
    page = ea9_objects.Screen(number, f"Screen {number}", (obj,), panel=PANEL_EA3_4IN)
    tags = {name: _read(Tag(name, TagDataType.DISCRETE), source) for name in ("RUN", "GO")}
    return ScreenProject(
        PANEL_EA3_4IN, micro.of_project([page], source), tags, (), "EA3-T4CL", alarms=(alarm,)
    )


def _old_screens(tag: Tag, number: int) -> _File:
    old = _project(tag, number)
    return _File([replace(page, panel=None) for page in old.screens], old.tags)


def _old_objects(tag: Tag, number: int) -> _File:
    old = _project(tag, number)
    return _File([ea9_objects.Screen(number, "Own", old.screens[0].objects)], old.tags)


def _old_alarms(tag: Tag, number: int) -> _File:
    old = _project(tag, number)
    return _File([], old.tags, old.alarms)


def _moved(tag: Tag, number: int, tags: Any = None) -> _File:
    old = replace(_project(tag, number), alarms=())
    new = move.move_screens(old, PANEL_7IN, tags=tags, allow_loss=True)
    return _File(list(new.screens), new.tags)


def _alarm(tag: Tag, number: int) -> _File:
    return _File([], {}, (MicroAlarm(f"Fault {number}", when(tag, "==", 1)),))


# Each way from an argument to a file: a function of a tag and the number of its screen.
WAYS: dict[str, Callable[[Tag, int], _File]] = {
    "Panel.tags": lambda tag, n: _panel(n, lambda: lamp("Lamp", tag=tag.tag_name), tags=[tag]),
    "Popup.tag": _popup,
    "when.tag": lambda tag, n: _panel(n, lambda: button("B", tag="X", visible=when(tag, "==", 1))),
    "MicroAlarm.condition": _alarm,
    "MicroAlarm.project": _old_alarms,
    "MicroAlarm.known_tags": _old_alarms,
    "ScreenProject.screens": _old_screens,
    "Screen.objects": _old_objects,
    "move_screens.project": _moved,
    "move_screens.tags": lambda tag, n: _moved(tag, n, [tag]),
}
# The tests below pass two projects to each of these.
CHECKED = {
    f"{name}.{argument}"
    for name, arguments in {
        "write_ea9": ("screens", "tags"),
        "write_micro": ("screens", "tags", "alarms"),
        "write_tags_csv": ("tags",),
        "format_tags_csv": ("tags",),
        "write_script": ("project",),
        "ScreenProject": ("tags", "alarms"),
    }.items()
    for argument in arguments
}
NO_WAY = {
    "check_languages.screens": "It reads the texts of the screens, and writes no file.",
    "write_micro_alarms.alarms": "It writes no tag. test_the_alarms_of_another_project in "
    "tests/test_micro_alarm_file.py tests that it refuses a tag that is another one in the file.",
    "set_language_text.records": "They are messages, events and rows of Language Edit.",
    "set_language_text.texts": "They are the texts of a language.",
    "ScreenProject.messages": "They have no tag.",
}
OF_ALARMS = {"MicroAlarm.condition", "MicroAlarm.project", "MicroAlarm.known_tags"}
# These are only for the panels of `write_ea9`.
NOT_MICRO = {"Popup.tag", "move_screens.project", "move_screens.tags"}


def test_each_argument_that_accepts_a_tag_has_a_way() -> None:
    # A `tag: str`, as in the triggers of the Event Manager, is only a name.
    kinds = re.compile(
        r"\b(Tag|When|MicroAlarm|ScreenProject|Screen|ScreenObject|Panel|object|Any)\b"
    )
    found = set()
    for module in (pycmore, screens, move):
        for name in module.__all__:
            value = getattr(module, name)
            if not callable(value) or name in FUNCTIONS or isinstance(value, type(Any)):
                continue
            try:
                parameters = inspect.signature(value).parameters.values()
            except ValueError:  # An exception of Python has no signature.
                continue
            found |= {f"{name}.{p.name}" for p in parameters if kinds.search(str(p.annotation))}
    assert found == WAYS.keys() - {"Screen.objects"} | CHECKED | NO_WAY.keys()


def _both(way: str, other: str, tags: Iterable[Tag]) -> tuple[Any, ...] | None:
    """Return the screens, the tags and the alarms of two ways together, or None if no panel has both."""
    if not OF_ALARMS.isdisjoint((way, other)) and not NOT_MICRO.isdisjoint((way, other)):
        return None
    one, two = (
        WAYS[each](tag, n) for n, (each, tag) in enumerate(zip((way, other), tags, strict=True), 1)
    )
    pages = [*one.screens, *two.screens]
    if OF_ALARMS.isdisjoint((way, other)):
        return [replace(page, panel=None) for page in pages], one.tags | two.tags, {}
    # The writer stops before it looks at the objects, so they need not fit a C-more Micro.
    pages = [replace(page, panel=PANEL_EA3_4IN) for page in pages]
    return pages, one.tags | two.tags, {"alarms": (*one.alarms, *two.alarms)}


@pytest.mark.parametrize("second", ["RUN", "GO"], ids=["one name", "two names"])
@pytest.mark.parametrize("other", WAYS)
@pytest.mark.parametrize("way", WAYS)
def test_the_parts_of_two_projects_make_no_file(way: str, other: str, second: str) -> None:
    if (parts := _both(way, other, _bits(second))) is None:
        pytest.skip("write_micro has the alarms, and write_ea9 the popups and the moved screens.")
    pages, tags, alarms = parts
    _refused(pages, tags, **alarms)


@pytest.mark.parametrize("way", WAYS)
def test_the_parts_of_one_project_go_with_your_own(way: str) -> None:
    run, _ = _bits("GO")
    own = Device("click", "LINE1", ip="192.0.2.10").tag("OWN", "C1")
    typed = replace(run, tag_name="OWN", device=Device("click serial"))
    for tag in (_read(Tag("OWN", TagDataType.DISCRETE), FILES[0]), own, typed):
        other = "MicroAlarm.condition" if way in OF_ALARMS else "when.tag"
        parts = _both(way, other, (run, tag))
        assert parts is not None
        _write(*parts[:2], **parts[2])


def test_the_tags_of_a_writer_have_a_project_too() -> None:
    run, go = _bits("GO")
    objects = (PushButton("PB", Rect(10, 60, 90, 50), tag="RUN"),)
    for size, alarms in ((PANEL_7IN, {}), (PANEL_EA3_4IN, {"alarms": ()})):
        page = [ea9_objects.Screen(1, "Main", objects, panel=size)]
        for tags in ([run, go], {"RUN": run, "GO": go}):
            _refused(page, tags, **alarms)
        _write(page, [run], **alarms)
        # The screen is from the first project, and all tags from the second one.
        _refused(micro.of_project(page, FILES[0]), [go], **alarms)


def test_a_project_with_the_screens_of_another_one_is_refused(tmp_path: Path) -> None:
    one, two = (_project(tag, n) for n, tag in enumerate(_bits("GO"), 1))
    pages = (*one.screens, *two.screens)
    for mixed in (
        replace(one, screens=pages),
        replace(one, screens=pages, tags=one.tags | two.tags),
        replace(one, screens=two.screens),
        replace(one, tags=two.tags),
        # The button of the second project still names RUN.
        replace(one, screens=pages, tags={"RUN": one.tags["RUN"]}),
    ):
        _refused(mixed.screens, mixed.tags, alarms=())
        with pytest.raises(ValueError, match=REFUSED):
            move.move_screens(mixed, PANEL_7IN, allow_loss=True)
        with pytest.raises(ValueError, match=REFUSED):
            write_script(tmp_path / "a.py", replace(mixed, path=Path("one.mgp")))
    with pytest.raises(ValueError, match=REFUSED):
        write_script(tmp_path / "a.py", replace(one, alarms=two.alarms, path=Path("one.mgp")))
    with pytest.raises(ValueError, match=REFUSED):
        move.move_screens(one, PANEL_7IN, tags=two.tags, allow_loss=True)
    assert not [*tmp_path.iterdir()]


def test_the_tags_of_a_writer_replace_those_of_the_panel_block() -> None:
    """The user drew the screens, and then the file has nothing of the first project."""
    one, two = _bits("RUN")
    with Panel(PANEL_7IN, tags=[one]) as hmi, Screen(1, "Main"):
        lamp("Lamp", tag="RUN")
    _write(hmi, [two])


def test_the_error_names_both_ways_out() -> None:
    run, go = _bits("GO")
    with pytest.raises(ValueError, match=REFUSED) as caught:
        _write([], [run, go])
    advice = 'dataclasses.replace(tag, device=Device("click serial", "OTHER", station=3))'
    assert str(caught.value).endswith(
        f"Or type the PLC of each tag from two.mgp yourself: {advice}. If both projects have a tag with the same "
        "name, also pass tag_name= with another one."
    )
    changed = eval(advice, {"dataclasses": dataclasses, "tag": go, "Device": Device})
    _write([], [run, changed])
    # An old screen has only the names of its tags, and both projects have the same names. So it runs OTHER if
    # the typed tags take the place of its own.
    for count in (1, 2):
        pages = [page for n in range(count) for page in _project((run, go)[n], n + 1).screens]
        with pytest.raises(ValueError, match=REFUSED) as caught:
            _write(pages, [run, go], alarms=())
        assert str(caught.value).endswith("Write a file for each project, and import both.")


def test_an_internal_tag_is_of_no_machine() -> None:
    pages = [
        _read(Tag(name, TagDataType.DISCRETE), file) for name, file in zip("AB", FILES, strict=True)
    ]
    pages = [replace(tag, device=None, address="") for tag in pages]
    pages = [
        replace(tag, _origin=Origin(tag, Cells("", ""), file))
        for tag, file in zip(pages, FILES, strict=True)
    ]
    _write([], pages)


@pytest.mark.parametrize(
    "write", [write_tags_csv, lambda _, tags, **more: format_tags_csv(tags, **more)]
)
def test_the_tag_csv_has_the_tags_of_one_project(write: Any, tmp_path: Path) -> None:
    path = tmp_path / "tags.csv"
    with pytest.raises(ValueError, match=REFUSED):
        write(path, _bits("GO"))
    assert not path.exists()
    write(path, _bits("GO")[:1])
    # check_limits is for a limit of C-more, and not for two machines in one file.
    two = [Device("click", ip=f"192.0.2.{n}").tag(f"T{n}", "C1") for n in (10, 20)]
    for tags in (_bits("GO"), two):
        with pytest.raises(ValueError) as caught:
            write(path, tags, check_limits=False)
        assert "check_limits" not in str(caught.value)


def _panel_of(plc: Device, number: int, uses: str) -> Any:
    """Return a panel that knows the tags RUN and GO of *plc*. Its button writes *uses*."""
    with Panel(PANEL_7IN, tags=[plc.tag("RUN", "C1"), plc.tag("GO", "C2")]) as hmi:
        with Screen(number, f"Screen {number}", title_bar=False):
            button("Press", tag=uses, role="start")
    return hmi


@pytest.mark.parametrize("name", ["LINE1", "DEV001"], ids=["two names", "one name"])
def test_an_object_never_gets_the_tag_of_another_machine(name: str) -> None:
    one = Device("click", name, ip="192.0.2.10")
    two = Device("click", "LINE2" if name == "LINE1" else name, ip="192.0.2.20")
    a, b = _panel_of(one, 1, "RUN"), _panel_of(two, 2, "GO")
    pages = [*a.screens, *b.screens]
    project = ScreenProject(PANEL_7IN, tuple(pages), b.tags, ())
    for screens_, tags in (
        (pages, a.tags | b.tags),
        (pages, [*b.tags.values()]),
        (a.screens, b.tags),
        (project.screens, project.tags),
    ):
        with pytest.raises(ValueError, match="button .* got the tag 'RUN' of") as caught:
            _write(screens_, tags)
        assert repr(one) in str(caught.value) and repr(two) in str(caught.value)
        assert "\n" not in str(caught.value)
    with pytest.raises(ValueError, match="got the tag 'GO' of"):
        _write(pages, b.tags | a.tags)
    # The PLC and the panel are two places too.
    with pytest.raises(ValueError, match="and tags= has 'RUN' of the panel"):
        _write(a.screens, [Tag("RUN", TagDataType.DISCRETE)])
    # With the block itself, the user writes the same screens for the second machine.
    _write(a, b.tags)
    _write(a.screens, a.tags)
    _write(a.screens, [Device("click", name).tag("RUN", "C9")])


def test_an_old_screen_never_gets_the_tag_of_another_machine() -> None:
    """The file has only the name of a tag, so the reader has to give the object the tag itself."""
    old = _project(_bits("RUN")[0], 1)
    advice = r"old = dataclasses\.replace\(old, tags=tags\)"
    refused = rf"PushButton 'PB' on screen 1 got the tag 'RUN' of .* from one\.mgp, .*{advice}"
    line = Device("click", "LINE2", ip="192.0.2.20")
    hmi = _panel_of(line, 2, "GO")
    pages = [replace(page, panel=None) for page in old.screens]
    for screens_, tags in (([*pages, *hmi.screens], old.tags | hmi.tags), (pages, hmi.tags)):
        with pytest.raises(ValueError, match=refused):
            _write(screens_, tags)
    # The same PLC with another type of address is no other machine.
    _write(pages, [Device("click serial").tag("RUN", "C9")])

    # Do what the error says. The tags of a script are often a list.
    for tags in (hmi.tags, [*hmi.tags.values()]):
        new = replace(old, tags=tags)
        assert new.tags == hmi.tags
        pages = [replace(page, panel=None) for page in new.screens]
        _write([*pages, *hmi.screens], new.tags)
        with pytest.raises(ValueError, match="got the tag 'RUN'"):
            _write(pages, old.tags)
    # A project with other screens too: those of a panel keep the tags of the panel.
    both = replace(old, screens=(*old.screens, *hmi.screens))
    with pytest.raises(ValueError, match="got the tag 'GO' of"):
        _write([replace(page, panel=None) for page in both.screens], both.tags)


def test_an_old_alarm_never_gets_the_tag_of_another_machine() -> None:
    old = _project(_bits("RUN")[0], 1)
    tags = _panel_of(Device("click", "LINE2", ip="192.0.2.20"), 2, "GO").tags
    with pytest.raises(ValueError, match="Alarm 1 'Fault 1' got the tag 'RUN' of .* from one"):
        _write([], tags, alarms=old.alarms)
    _write([], tags, alarms=replace(old, tags=tags).alarms)
    _write([], old.tags, alarms=old.alarms)
    # An alarm that the user typed means the tag of the file.
    _write([], tags, alarms=[MicroAlarm("Own", when("RUN", "==", 1))])


def test_the_tags_of_the_target_are_no_second_project(monkeypatch: pytest.MonkeyPatch) -> None:
    """On the old screens, their names then mean the tags of the target."""
    run, _ = _bits("RUN")
    old, new = _project(run, 1), _project(run, 1).tags
    target = replace(FILES[1], where="plant.eap9", micro=False)
    new = {name: _read(Tag(name, TagDataType.DISCRETE), target) for name in new}
    _refused_as = r"from two old projects, one\.mgp and plant\.eap9\."
    pages = [replace(page, panel=None) for page in old.screens]
    with pytest.raises(ValueError, match=_refused_as):
        _write(pages, new)
    monkeypatch.setattr(project, "target_project", lambda *_, **__: target)
    for tags in (new, old.tags | new, old.tags):
        with pytest.raises(_Planned):
            write_ea9("a.eap9", pages, tags, workspace="plant.eap9")
    # A third project is still one too many.
    (_, third) = _bits("OTHER")
    with pytest.raises(ValueError, match="from two old projects"):
        write_ea9("a.eap9", pages, [*new.values(), third], workspace="plant.eap9")
    # The PLC of the target can have another address, and the user has said which project the file is for.
    row = replace(ROW, settings={"Port": 1, "StationNumber": 7})
    moved = replace(target, devices={"DEV001": row})
    monkeypatch.setattr(project, "target_project", lambda *_, **__: moved)
    there = [replace(_read(tag, moved), device=row.device()) for tag in new.values()]
    there = [replace(t, _origin=Origin(t, Cells("C", "1"), moved)) for t in there]
    with pytest.raises(_Planned):
        write_ea9("a.eap9", pages, there, workspace="plant.eap9")
    monkeypatch.setattr(project, "target_project", lambda *_, **__: target)
    # The screens of the target are not its tags, and their names could mean those of the old project.
    both = [*pages, *micro.of_project([ea9_objects.Screen(9, "Target", pages[0].objects)], target)]
    with pytest.raises(ValueError, match="from two old projects"):
        write_ea9("a.eap9", both, old.tags, workspace="plant.eap9")


@pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")
def test_two_files_are_two_projects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The files are the same, byte for byte."""
    old = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51" / "alarms.mgp"
    paths = [tmp_path / name for name in ("one.mgp", "two.mgp")]
    for path in paths:
        path.write_bytes(old.read_bytes())
    monkeypatch.chdir(tmp_path)
    one, same, two = map(read_micro, (paths[0], "one.mgp", paths[1]))
    assert one == same == two and one.alarms and any(tag.device for tag in one.tags.values())
    pages = [replace(page, number=page.number + 100) for page in same.screens]
    _write([*one.screens, *pages], one.tags, alarms=same.alarms)
    for screens_, tags, alarms in (
        (one.screens, one.tags, two.alarms),
        (one.screens, two.tags, one.alarms),
        (two.screens, one.tags, one.alarms),
    ):
        with pytest.raises(ValueError, match="are from two old projects"):
            _write(screens_, tags, alarms=alarms)
