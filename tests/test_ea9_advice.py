"""Test what a user needs on the first day: calls without a label, and what the messages advise."""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from functools import partial
from itertools import product
from typing import Any, NamedTuple

import pytest

from pycmore.ea9 import _advice
from pycmore.ea9._arguments import MEANT
from pycmore.ea9._calls import KINDS, Common
from pycmore.ea9._schema import Frame
from pycmore.ea9.build import PANEL_EA3_4IN, PANEL_EA3_6IN, PanelSize
from pycmore.screens import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_15IN,
    PANEL_EA9_6IN,
    PLANT_LIGHT,
    Font,
    LayoutWarning,
    Style,
    bar,
    box,
    button,
    circle,
    clock,
    column,
    gauge,
    grid,
    group,
    lamp,
    line,
    numeric_display,
    numeric_entry,
    pages,
    panel,
    popup,
    recipe_button,
    row,
    screen,
    screen_button,
    selector,
    stack,
    switch,
    text,
    title_bar,
    valve,
    when,
)
from pycmore.tags import Device, Tag, TagDataType

from .ea9_reports import Report, report, whole_texts
from .test_ea9_feel import EACH_FORM, NEEDED_ON_MICRO, _good, _parameters, _values
from .test_ea9_sizes import framed
from .test_micro_drawings import installed  # noqa: F401

T = TagDataType
TAGS = [
    *(Tag(name, T.DISCRETE) for name in ("Bit", "Bit2", "Pump Run")),
    Tag("Pump Speed", T.SIGNED_INT_16),
    Tag("A", T.SIGNED_INT_16),
]
SIZES = {
    "7 inch": PANEL_7IN,
    "4 inch": PANEL_4IN,
    "EA3-T4CL": PANEL_EA3_4IN,
    "EA3-T6CL": PANEL_EA3_6IN,
}
SHARED = tuple(Common.__annotations__)
OWN = {
    name: [p for p in inspect.signature(kind.function).parameters if p != "common"]
    for name, kind in KINDS.items()
}


def said(
    fill: Callable[[], object], size: PanelSize = PANEL_7IN, tags: Any = TAGS, **options: Any
) -> tuple[Report, list[Any]]:
    """Return what a screen that *fill* fills says, and its objects."""
    hmis = []

    def build() -> None:
        with panel(size, tags=tags, **options) as hmi, screen(1, "Test"):
            fill()
        hmis.append(hmi)

    found = report(build)
    objects = hmis[0].screens[0].objects if hmis else ()
    return found, [obj for obj in objects if not obj.name.startswith("ST_")]


def error(fill: Callable[[], object], **options: Any) -> str:
    (problem,) = said(fill, **options)[0].errors
    return problem


def warned(fill: Callable[[], object], **options: Any) -> list[str]:
    errors, found = said(fill, **options)[0]
    assert errors == ()
    return list(found)


# No label


def _call(function: str, form: int, label: Any) -> None:
    """Call *function* with *label*, and with the arguments that its form needs."""
    arguments = {k: v for k, v in _good(function, form).items() if k != "label"}
    KINDS[function].function(label, **arguments)


LABELED = {name: each for name, each in EACH_FORM.items() if next(iter(OWN[each[0]])) == "label"}


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name", LABELED)
def test_an_object_without_a_label_has_no_problem_in_any_frame(name: str, size: str) -> None:
    function, form = LABELED[name]
    for frame in Frame:
        options: Any = {"theme": framed(frame), "tags": None}
        labeled, before = said(lambda: _call(function, form, "Speed"), SIZES[size], **options)
        if labeled.errors:
            # A C-more Micro does not have the type, or not a selector with a Discrete tag for each button.
            assert "cannot write" in labeled.errors[0] or name == "selector-tags"
            continue
        found, (obj, *parts) = said(lambda: _call(function, form, ""), SIZES[size], **options)
        assert found.errors == () and set(found.warnings) <= set(labeled.warnings)
        if parts:  # On a C-more Micro, the label is an object of its own.
            assert len(parts) == len(before) - 2
        else:
            assert obj.shown_label() is None and obj.label.text is None
        height, usual = (
            each.whole.rect.height if each.whole else each.rect.height for each in (obj, before[0])
        )
        assert height >= min(60, usual)
        if function != "trend":  # Its height depends on the screen.
            assert height <= usual


def test_the_space_of_the_label_goes_away() -> None:
    def height(label: str, size: PanelSize) -> int:
        return said(lambda: numeric_entry(label, tag="A"), size)[1][0].rect.height

    assert (height("Speed", PANEL_7IN), height("", PANEL_7IN)) == (96, 72)
    # Four rows of numbers fit below a title bar and a line of headings.
    assert warned(lambda: _table(4)) == []


def _table(rows: int) -> None:
    with row():
        for heading in ("Loop", "Actual", "Setpoint"):
            text(heading, width=200)
    with grid(3):
        for n in range(rows):
            text(f"Loop {n}")
            numeric_display("", tag="A")
            numeric_entry("", tag="A", limits=(0, 100))


@pytest.mark.parametrize("label", [{}, {"label": ""}, {"settings": {"label": ""}}])
def test_an_empty_label_of_a_button_is_none(label: dict[str, Any]) -> None:
    _, (obj,) = said(lambda: button("Start", tag="Bit", **label))
    assert (obj.rect.width, obj.rect.height, obj.shown_label()) == (160, 80, None)


@pytest.mark.parametrize("name", [name for name in LABELED if not name.startswith("trend")])
def test_a_label_that_is_none_is_an_error(name: str) -> None:
    problem = error(lambda: _call(*LABELED[name], None), tags=None)
    assert problem.endswith('label is None. Pass a text, or "" for an object without a label.')


def test_the_name_of_an_object_without_a_label_follows_from_its_tag() -> None:
    _, objects = said(lambda: (lamp("", tag="Pump Run"), clock("")))
    assert [obj.name for obj in objects] == ["IL_Pump_Run", "CK"]


# An argument that a function does not have


@pytest.mark.parametrize(
    ("call", "advice"),
    [
        (lambda **o: numeric_display("L", tag="A", **o), {"unit": "suffix="}),
        (lambda **o: numeric_entry("L", tag="A", **o), {"min": "limits=", "max": "limits="}),
        (lambda **o: lamp("L", tag="Bit", **o), {"color": "role="}),
        (lambda **o: button("L", tag="Bit", **o), {"toggle": 'action="toggle"'}),
        (lambda **o: bar("L", tag="A", limits=(0, 1), **o), {"direction": "look="}),
        (lambda **o: bar("L", tag="A", limits=(0, 1), **o), {"orientation": "look="}),
        (lambda **o: lamp("L", tag="Bit", **o), {"x": "at=(", "y": "at=("}),
        (lambda **o: text("L", **o), {"size": "font=Font("}),
        (lambda **o: recipe_button("L", **o), {"value": "values="}),
        (lambda **o: recipe_button("L", **o), {"value_from": "values_from="}),
        (lambda **o: lamp("L", tag="Bit", **o), {"widht": "width="}),
    ],
)
def test_the_error_for_a_wrong_argument_names_the_right_one(
    call: Callable[..., object], advice: dict[str, str]
) -> None:
    problem = error(lambda: call(**dict.fromkeys(advice, 1)))
    *some, last = (f"{name}=" for name in advice)
    verb = "are not arguments of" if some else "is not an argument of"
    assert f": {', '.join(some)}{' and ' if some else ''}{last} {verb} " in problem
    (right,) = set(advice.values())
    assert problem.partition(". ")[2].startswith(f"Pass {right}")


def test_a_wrong_argument_comes_with_the_other_problems() -> None:
    def fill() -> None:
        lamp("One", tag="Bit", color="red", role="blue")
        valve("Two", open="Bit", closed="Bit2")
        gauge("Three", tag="A", min=0, max=100)  # ty: ignore[missing-argument]
        lamp(tag="Bit")  # ty: ignore[missing-argument]

    problems = said(fill)[0].errors
    assert [problem.partition(": ")[2].partition(" at ")[0] for problem in problems] == [
        'lamp "One" (Bit)',
        'lamp "One" (Bit)',
        'valve "Two"',
        'gauge "Three" (A)',
        "lamp (Bit)",
    ]
    assert "color= is not" in problems[0] and "role is 'blue'" in problems[1]
    # The problem says nothing about `opened=` and `limits=`, which these calls also lack.
    assert problems[2].endswith("open= is not an argument of valve. Pass opened=.")
    assert problems[3].endswith("Pass limits=(0, 100), for example.")
    assert 'label is missing. Pass a text, or "" for an object without a label.' in problems[4]


def test_a_missing_argument_names_the_line_of_the_call() -> None:
    def fill() -> None:
        gauge("Speed", tag="A")  # ty: ignore[missing-argument]

    line = inspect.getsourcelines(fill)[1] + 1
    assert f"test_ea9_advice.py:{line}" in error(fill) and "limits= is missing." in error(fill)


def test_an_argument_of_another_function_names_that_function() -> None:
    problem = error(lambda: bar("L", tag="A", limits=(0, 9), zones={}))
    assert problem.endswith("zones= is not an argument of bar. Only gauge accepts it.")


def test_a_name_that_nothing_resembles_lists_the_arguments() -> None:
    problem = error(lambda: lamp("L", tag="Bit", qqq=1))
    assert problem.endswith(f"qqq= is not an argument of lamp. {_all('lamp')}")


SHARED_VALUES: dict[str, Any] = {"width": 200, "at": (100, 200, 300, 300), "visible": "Bit"}
SHARED_VALUES["font"] = Font("Arial", 20)


def _advised(function: str, advice: str) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """Yield each name that *advice* tells the user to pass, and calls that do so."""
    kind = KINDS[function]
    if found := re.match(r"Pass (.*), for example\.", advice):
        code = found[1].replace("(x, y, width, height)", "(100, 200, 300, 300)")
        names = {"Font": Font, "when": when}
        yield code.partition("=")[0], [eval(f"dict({code})", names)]  # noqa: S307
    elif found := re.match(r"Pass (\w+)=\.", advice):
        name = found[1]
        values = [SHARED_VALUES[name]] if name in SHARED_VALUES else []
        values += [v for p in _parameters(function) if p.name == name for v in _values(function, p)]
        if name == "role":
            values = [role for cls in kind.classes for role in cls.ROLES]
        yield name, [{name: value} for value in values]
    elif found := re.search(rf'Write {function}\("(.*)", on="(.*)", \.\.\.\)\.$', advice):
        yield "on", [{"text": found[1], "on": found[2]}]
    else:
        assert advice.startswith(("Only ", f"{function} accepts ")), advice


@pytest.mark.parametrize("size", ["7 inch", "EA3-T4CL"])
@pytest.mark.parametrize("name", EACH_FORM)
def test_pycmore_accepts_what_it_advises(name: str, size: str) -> None:
    function, form = EACH_FORM[name]
    kind, good = KINDS[function], _good(function, form)
    needed = NEEDED_ON_MICRO.get(function, {}) if SIZES[size].micro else {}
    settings = {path for cls in kind.classes for path in kind.settings(cls)}
    tried = {*MEANT, *settings, *(path.rpartition(".")[2] for path in settings)}
    tried |= {argument for own in OWN.values() for argument in own}
    tried -= {*OWN[function], *SHARED}

    def told(inside: Any, *calls: dict[str, Any]) -> tuple[str, ...]:
        """Return the errors and the warnings about *calls* in one screen."""

        def add() -> None:
            with inside():
                for call in calls:
                    own = {"settings": needed | call.get("settings", {})} if needed else {}
                    kind.function(**{**good, **call, **own})

        found = said(add, SIZES[size], tags=None)[0]
        return (*found.errors, *found.warnings)

    def accepts(inside: Any, argument: str, call: dict[str, Any]) -> bool:
        # A problem or a warning about the argument starts with its name.
        about = re.compile(rf"(: |\) |has ){re.escape(argument)}(=| is | has )")
        found = [each for each in told(inside, call) if about.search(each)]
        # It can say what else the call needs, or which tag works there.
        others = (
            "It needs a tag. Add",
            "looks the same",
            "it can use only the tag of the text_display. Pass visible=",
        )
        return all(any(other in each for other in others) for each in found)

    for inside in (nullcontext, row):
        wrong = re.compile(rf": (\S+)= is not an argument of {function}\. (.*)")
        problems = told(inside, *({each: 1} for each in sorted(tried)))
        if "cannot write" in problems[0]:
            return  # A C-more Micro does not have the type.
        advices = {found[1]: found[2] for each in problems if (found := wrong.search(each))}
        assert advices.keys() == tried
        for advice in set(advices.values()):
            for argument, calls in _advised(function, advice):
                # One value that pycmore accepts is enough.
                assert any(accepts(inside, argument, call) for call in calls), advice


@pytest.mark.parametrize(
    ("call", "advice"),
    [
        (lambda: any_("screen_button")("M", screen=1), "Pass to=."),
        (lambda: any_("lamp")(text="S", tag="Bit"), "Pass label=."),
        (lambda: any_("lamp")(title="S", tag="Bit"), "Pass label=."),
        (lambda: any_("trend")("S", tag="A", limits=(0, 9), unit="rpm"), "trend accepts label,"),
        (lambda: any_("text")("S", align="left"), "text accepts text,"),
        (lambda: any_("lamp")("S", tag="Bit", state="Bit2"), "lamp accepts label,"),
        (lambda: any_("numeric_display")("S", tag="A", value=3), "numeric_display accepts label,"),
        (lambda: any_("button")("S", tag="Bit", value=1), "button accepts text,"),
        (lambda: any_("selector")("M", tag="A", values={1: "a"}), "Pass states=."),
        (lambda: any_("lamp")("S", tag="Bit", font_size=1), 'Pass font=Font("Arial", 20), '),
        (lambda: any_("box")(font_size=1), "box accepts tag,"),
        (lambda: any_("lamp")("S", tag="Bit", border=1), "lamp accepts label,"),
        (lambda: any_("box")(border=1), "box accepts tag,"),
        (lambda: any_("lamp")("S", tag="Bit", blink=True), "lamp accepts label,"),
        (lambda: any_("text_display")("S", tag="A", role="on"), "text_display accepts label,"),
        (lambda: any_("bar")("S", tag="A", limits=(0, 9), zones={}), "Only gauge accepts it."),
        (
            lambda: any_("button")("S", tag="Bit", enabled="Bit2"),
            "Pass visible=. It hides the button while its condition is false.",
        ),
    ],
)
def test_the_first_advice_is_the_best_one(call: Callable[[], object], advice: str) -> None:
    problem = said(call)[0].errors[0]
    assert problem.partition("is not an argument of ")[2].partition(". ")[2].startswith(advice)


def any_(function: str) -> Any:
    """Return *function* for a type checker, which would reject the calls of these tests."""
    return KINDS[function].function


def test_an_argument_without_its_name_comes_with_the_other_problems() -> None:
    def fill() -> None:
        any_("lamp")("Pump", tag="Nope")
        any_("lamp")("Fan", "Bit")
        any_("numeric_entry")("Speed", "A")
        any_("lamp")("Fan", "Nope")
        any_("box")("Text")
        any_("lamp")("Fan", label="Pump", tag="Bit")

    first, *others = said(fill)[0].errors
    assert "tag is 'Nope'" in first
    assert [re.sub(r"^.*?\.py:\d+.*?\): ", "", each) for each in others] == [
        "lamp accepts 1 argument without a name, and this call has 2. Pass the tag by its name, as in "
        'lamp("Fan", tag="Bit").',
        "numeric_entry accepts 1 argument without a name, and this call has 2. Pass the tag by its name, as "
        'in numeric_entry("Speed", tag="A").',
        f"lamp accepts 1 argument without a name, and this call has 2. Pass 'Nope' by its name. {_all('lamp')}",
        "tag= is missing.",
        f"box accepts no arguments without a name, and this call has 1. Pass 'Text' by its name. {_all('box')}",
        "label has two values, 'Fan' and 'Pump'. Remove one.",
    ]


def _all(function: str) -> str:
    # A box has no text, so the list leaves out font=.
    shared = [name for name in SHARED if (function, name) != ("box", "font")]
    return (
        f"{function} accepts {', '.join(OWN[function])}, and also what every object accepts: "
        f"{', '.join(shared)}. "
        '"Screen settings API" in the docs of pycmore lists what settings= accepts.'
    )


@pytest.mark.parametrize("name", EACH_FORM)
def test_a_missing_argument_is_the_only_problem_that_it_gives(name: str) -> None:
    function, form = EACH_FORM[name]
    good = _good(function, form)
    for parameter in _parameters(function):
        if parameter.default is parameter.empty:
            call = {name: value for name, value in good.items() if name != parameter.name}
            problem = error(lambda call=call: any_(function)(**call), tags=None)
            assert re.search(rf": {parameter.name}=? is missing\.", problem)


def test_a_missing_argument_does_not_hide_a_wrong_tag() -> None:
    first, second = said(lambda: any_("gauge")("S", tag="Nope", min=0, max=9))[0].errors
    assert "min= and max= are not arguments of gauge. Pass limits=" in first
    assert "tag is 'Nope'. There is no tag" in second
    first, second = said(lambda: any_("selector")("S", tag="Nope", stats={1: "a", 2: "b"}))[
        0
    ].errors
    assert "stats= is not an argument of selector. Pass states=." in first
    assert "tag is 'Nope'. There is no tag" in second


@pytest.mark.parametrize("shape", [circle, line, box])
def test_none_as_the_angle_is_the_default_of_c_more(shape: Any) -> None:
    assert said(lambda: shape(settings={"angle": None}))[0].errors == ()


# The name of a tag


@pytest.mark.parametrize(
    "name", ["Pump_Run", "pump run", "PumpRun", "pumprun", "Pupm Run", "upmp_run", "Pmup Run"]
)
def test_a_tag_that_is_not_there_suggests_the_nearest_one(name: str) -> None:
    problem = error(lambda: lamp("Fan", tag=name))
    assert problem.endswith("no tag with that name in tags. Did you mean 'Pump Run'?")


@pytest.mark.parametrize(
    ("name", "tags", "question"),
    [
        ("Pump3", ["Pump1", "Pump2", "PUMP9"], ""),
        ("Pump", ["Pump1", "Pump2", "PUMP9"], ""),
        ("P1_12", ["P11_2", "P1_1_2"], ""),
        ("Valve_A", ["Valve_B"], ""),
        (
            "Pump1_Strat",
            ["Pump2_Start", "Pump1_Start", "Pump1_Stop"],
            " Did you mean 'Pump1_Start'?",
        ),
        ("Pump Run", ["Pumps Run", "Pump_Run"], " Did you mean 'Pump_Run'?"),
        ("run", ["Run", "RUN"], " Did you mean 'Run' or 'RUN'?"),
        (
            "Pump",
            ["Pumps", "Pomp", "Pum", "Pupm", "Upmp", "Pmup", "Pumpe"],
            " Did you mean 'Pupm', 'Upmp' or 'Pmup'?",
        ),
    ],
)
def test_the_suggested_tags(name: str, tags: list[str], question: str) -> None:
    problem = error(lambda: lamp("Fan", tag=name), tags=[Tag(each, T.DISCRETE) for each in tags])
    assert problem.endswith(f"There is no tag with that name in tags.{question}")


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("P1_Start", "P1_Stop"),
        ("Conveyor_Line_12_Start", "Conveyor_Line_12_Stop"),
        ("V1_Open", "V1_Close"),
        ("Conveyor_Line_12_Lock", "Conveyor_Line_12_Unlock"),
        ("Conveyor_Line_12_Increase", "Conveyor_Line_12_Decrease"),
        ("Conveyor_Line_12_Activate", "Conveyor_Line_12_Deactivate"),
        ("Conveyor_Line_12_Set", "Conveyor_Line_12_Reset"),
        ("Conveyor_Line_12_CW", "Conveyor_Line_12_CCW"),
        ("Conveyor_Line_12_LSH", "Conveyor_Line_12_LSL"),
        ("Conveyor_Line_12_Jog+", "Conveyor_Line_12_Jog-"),
        ("Pump1_Run", "Pump2_Run"),
        ("PUMPA_START", "PUMPB_START"),
        ("CONVA", "CONVB"),
        ("Sump_Run", "Pump_Run"),
        ("P1_Step", "P1_Stop"),
        ("P1_Reset", "P1_Preset"),
        ("P1_Left", "P1_Lift"),
        ("P1_Lower", "P1_Slower"),
        ("Tank_Fill", "Tank_Full"),
        ("XV101_Close", "XV101_Closed"),
        ("P1_Enable", "P1_Enabled"),
        ("LSHH", "LSHL"),
        ("LSHH", "LSLH"),
    ],
)
def test_a_suggested_tag_never_turns_an_action_around(one: str, other: str) -> None:
    for name, only in ((one, other), (other, one)):
        problem = error(lambda name=name: lamp("L", tag=name), tags=[Tag(only, T.DISCRETE)])
        assert problem.endswith("in tags.")


@pytest.mark.parametrize(
    ("to", "title"),
    [("Pump 1", "Pump 2"), ("Pump 3 Start", "Pump 3 Stop"), ("Pump A", "Pump B"), ("Fill", "Full")],
)
def test_a_suggested_title_never_names_another_machine_or_action(to: str, title: str) -> None:
    def fill() -> None:
        with panel(PANEL_7IN):
            with screen(1, "Test"):
                screen_button("Go", to=to)
            with screen(2, title):
                pass

    (problem,) = report(fill).errors
    assert problem.endswith("Pass the title of a screen of this panel, or its number.")


def test_the_advice_to_grow_leaves_out_an_object_with_a_place_of_its_own() -> None:
    def fill() -> None:
        with row(height=80):
            button("Jog", tag="Pump Run", at=(0, 100, 160, 80))
            for _ in range(5):
                button("Go", tag="Pump Run")

    found = warned(fill)[0]
    assert found.endswith("Or pass grow=1 to each button without at= in it, and they fit.")


def test_no_advice_to_grow_with_a_row_that_has_a_place_of_its_own() -> None:
    def fill() -> None:
        with row(height=80):
            with row(at=(0, 100, 500, 250)):
                button("Jog", tag="Pump Run", vertical="top", width=160)
            for _ in range(5):
                button("Go", tag="Pump Run")

    assert not any("grow=1" in each for each in warned(fill))


def test_the_listed_arguments_are_those_that_the_panel_has() -> None:
    for size, there in ((PANEL_7IN, True), (PANEL_EA3_6IN, False)):
        problem = error(lambda: button("Jog", tag="Pump Run", wobble=1), size=size)
        assert ("press_delay" in problem) is there
        assert "button accepts text, tag," in problem


def test_a_suggested_tag_has_a_type_that_fits() -> None:
    assert error(lambda: lamp("Fan", tag="Pump_Speed")).endswith("in tags.")
    assert error(lambda: gauge("Fan", tag="Pump_Run", limits=(0, 9))).endswith("in tags.")


# Back to a set of pages


def _links(**options: Any) -> dict[tuple[int, str], int]:
    with panel(PANEL_7IN, tags=TAGS) as hmi:
        for _ in pages("Inputs", range(5), per_screen=2, start=10, next="Outputs"):
            text("x")
        for _ in pages("Outputs", range(3), per_screen=2, start=20, **options):
            text("x")
        with screen(30, "Help", back="Inputs"):
            screen_button("In", to="Inputs")
    links: dict[tuple[int, str], int] = {}
    for made in hmi.screens:
        objects: Any = made.objects
        links |= {(made.number, o.name): o.screen for o in objects if o.name.startswith("SB_")}
    return links


def test_back_leads_to_the_last_page_that_the_operator_comes_from() -> None:
    links = _links(back="Inputs")
    assert (links[12, "SB_Next"], links[20, "SB_Back"]) == (20, 12)
    # Inputs does not lead to Help, so there the title finds its first page.
    assert (links[30, "SB_Back"], links[30, "SB_In"]) == (10, 10)
    # A number and the title of one page are exact.
    assert _links(back=10)[20, "SB_Back"] == 10
    assert _links(back="Inputs 2 of 3")[20, "SB_Back"] == 11


# One cause, one warning


def test_a_row_too_many_gives_one_warning_for_the_grid() -> None:
    def fill() -> None:
        with grid(2):
            for n in range(5):
                numeric_display(f"Actual {n}", tag="A")
                numeric_entry(f"Setpoint {n}", tag="A", limits=(0, 100))

    (warning,) = warned(fill)
    assert (
        " needs 544 pixels of height and has 388. The 5 rows need 480 and the gaps need 64. The highest "
        'object is numeric_display "Actual 0" (A) with 96. Remove 156 pixels.'
    ) in warning
    # With grow=1, each of the five rows has 64 pixels.
    assert warning.endswith(
        "Or pass grow=1 to each numeric_display and numeric_entry in it, and they fit."
    )


def test_the_same_line_of_code_gives_one_warning_that_names_each_object() -> None:
    def fill() -> None:
        with row():
            for name in ("Go", "Jog", "Stop"):
                button(name, tag="Bit", height=20)

    (warning,) = warned(fill)
    assert "3 objects are small for a finger." in warning
    assert re.findall(r"\d+  (Go|Jog|Stop) +160 x 20\n", warning) == ["Go", "Jog", "Stop"]


def test_a_warning_about_many_objects_always_names_the_stop() -> None:
    def fill() -> None:
        with grid(5):
            for n in range(20):
                role = "stop" if n == 15 else "secondary"
                button(f"B{n}", tag="Bit", action="toggle", role=role, width=70)

    (warning,) = warned(fill)
    assert "does this 20 times: " in warning
    assert re.findall(r"B\d+", warning.partition("times: ")[2]) == [
        *(f"B{n}" for n in range(7)),
        "B15",
    ]
    assert warning.endswith(' button "B15" (Bit) and 12 more.')


def test_a_warning_about_a_row_names_each_screen() -> None:
    def fill() -> None:
        for number in (2, 3):
            with screen(number, f"Page {number}"), row():
                lamp("Fan", tag="Bit", width=900)

    with pytest.warns(match="") as caught, panel(PANEL_7IN):
        fill()
    (warning,) = whole_texts(caught)
    assert warning.startswith('Screen 2 "Page 2": the row needs 900 pixels of width and has 768.')
    assert warning.endswith(" times: the row on screen 2 and the row on screen 3.")


def test_a_shape_over_a_start_and_a_stop_gives_a_warning_for_each() -> None:
    def fill() -> None:
        for name, x in (("Start", 200), ("Stop", 0)):
            button(name, tag="Bit", role=name.lower(), at=(x, 0, 100, 80))
        box(at=(0, 0, 400, 100))

    found = [each for each in warned(fill) if " overlaps button " in each]
    assert ["Start" in each for each in found] == [True, False]
    assert ["Stop" in each for each in found] == [False, True]
    assert not any("The same line" in each for each in found)


@pytest.mark.parametrize(
    "places",
    [
        ((700, 0, 160, 80), (790, 100, 160, 80)),  # Outside the panel.
        ((0, 460, 160, 80), (200, 440, 160, 80)),  # Below it.
    ],
)
def test_a_stop_with_other_numbers_has_its_own_warning(places: Any) -> None:
    def fill() -> None:
        for name, at in zip(("Jog", "Stop"), places, strict=True):
            button(name, tag=f"{name}_Bit", role="stop" if name == "Stop" else "secondary", at=at)

    jog, stop = warned(fill, tags=None)
    assert '"Jog"' in jog and '"Stop"' not in jog
    assert '"Stop"' in stop and '"Jog"' not in stop


def test_a_table_has_each_object_with_its_own_numbers() -> None:
    def fill() -> None:
        button("Jog", tag="Jog_Bit", at=(0, 0, 160, 58))
        button("Stop", tag="Stop_Bit", role="stop", at=(0, 100, 160, 24))

    (both,) = warned(fill, tags=None)
    assert re.findall(r"\d+  (\w+) +(\d+ x \d+)\n", both) == [
        ("Jog", "160 x 58"),
        ("Stop", "160 x 24"),
    ]


@pytest.mark.parametrize("across", [False, True])
def test_a_grid_that_is_too_full_does_not_hide_a_stop_in_a_track_of_a_fixed_size(
    across: bool,
) -> None:
    def fill() -> None:
        tracks = ["50px", 1, 1, 1, 1, 1]
        with grid(tracks) if across else grid(1, tracks):
            button("Stop", tag="Bit", role="stop")
            for n in range(5):
                numeric_display(f"N{n}", tag="A")

    full, stop = warned(fill)
    side, needs = ("width", 160) if across else ("height", 80)
    assert re.search(f"the grid .* needs {1130 if across else 610} pixels of {side}", full)
    assert re.search(rf'button "Stop" .* needs {needs} pixels of {side} and its cell', stop)


def test_the_warning_about_buttons_that_toggle_has_the_tag_of_each() -> None:
    def fill() -> None:
        with row():
            for tag in ("Bit", "Bit2", "Pump Run"):
                button(tag, tag=tag, action="toggle")

    (found,) = warned(fill)
    assert "3 buttons toggle a bit, and they look the same while it is on and off" in found
    assert re.findall(r"\(([^,()]*), line", found) == ["Bit", "Bit2", "Pump Run"]
    assert '"Bit" (Bit)' not in found


@pytest.mark.parametrize("other", [{}, {"lamp": "Bit2"}], ids=["toggle", "lamp"])
def test_a_warning_about_presses_names_each_stop(other: Any) -> None:
    def add(role: str) -> None:
        action = "momentary_on" if other else "toggle"
        button(role, tag="Bit", action=action, role=role, **other)

    with pytest.warns(LayoutWarning), panel(PANEL_7IN, tags=TAGS) as hmi:
        for number in range(1, 13):
            with screen(number, f"Page {number}"):
                add("stop" if number in (10, 12) else "secondary")
    (found,) = (each for each in hmi.warnings if "looks the same" in each)
    assert "does this 12 times: " in found
    assert re.findall(r'"stop" \(\w+\) on screen (\d+)', found) == ["10", "12"]


def test_a_warning_about_presses_has_the_whole_path_of_the_script() -> None:
    code = """
with panel(PANEL_7IN, tags=TAGS), screen(1, "Main"):
    button("Go", tag="Bit", action="toggle")
"""
    path = "C:/work at home/line at 3.py"
    with pytest.warns(LayoutWarning) as caught:
        exec(compile(code, path, "exec"), dict(globals()))
    (found,) = caught
    # Python prints this path. It is no file, so Python finds no line of code to print after the warning.
    assert (found.filename, found.lineno) == (f"panel() at {path}", 2)
    assert f'{path}:3: press  "Go" toggles' in str(found.message)
    assert any('button "Go" (Bit) toggles' in text for text in whole_texts(caught))


def test_different_addresses_do_not_become_one_warning() -> None:
    plc = Device("click")
    tags = [plc.tag("A1", "C1"), plc.tag("A2", "C1"), plc.tag("B1", "C2"), plc.tag("B2", "C2")]
    found = warned(lambda: _lamps("A1", "A2", "B1", "B2"), tags=tags)
    assert len(found) == 2 and not any("times" in text for text in found)


def _lamps(*tags: str) -> None:
    with row():
        for tag in tags:
            lamp(tag, tag=tag)


# grow=1


def _tiles(grow: int | None, size: PanelSize) -> list[str]:
    def fill() -> None:
        with row(grow=1):
            for n in (1, 2):
                with group(f"Pump {n}", grow=1):
                    with row():
                        lamp("Running", tag="Bit", grow=grow)
                        numeric_display("Speed", tag="A", grow=grow)

    return warned(fill, size=size)


def _choice(grow: int | None, size: PanelSize) -> list[str]:
    def fill() -> None:
        with row(grow=1):
            for n in (1, 2):
                with group(f"Pump {n}", grow=1):
                    tags = {"Bit": "Hand", "Bit2": "Auto"}
                    selector("Mode", tags=tags, off="Off", grow=grow)

    return warned(fill, size=size)


@pytest.mark.parametrize("tiles", [_tiles, _choice])
def test_two_tiles_beside_each_other_get_the_advice_to_grow(tiles: Any) -> None:
    found = tiles(None, PANEL_7IN)
    assert found and all("Or pass grow=1 to " in each for each in found)
    assert tiles(1, PANEL_7IN) == []


def test_no_advice_to_grow_if_the_objects_become_too_small() -> None:
    def many() -> None:
        with row():
            for n in range(20):
                button(f"B{n}", tag="Bit")

    def long() -> None:
        with row():
            for _ in range(8):
                button("Unconfirmed", tag="Bit")

    def fixed() -> None:
        with row():
            for _ in range(6):
                button("Go", tag="Bit", width=160)

    for fill in (many, long, fixed):
        found = warned(fill)
        assert any("the row" in text for text in found)
        assert not any("grow=1" in text for text in found)


def test_no_advice_to_grow_if_only_other_objects_would_gain() -> None:
    def fill() -> None:
        with row():
            switch("Run", tag="Bit")
            with group("At", at=(300, 0, 100, 400)):
                button("Go", tag="Bit", width=200)

    assert not any("grow=1" in text for text in warned(fill))


def _pages(*counts: int) -> list[str]:
    """Return the warnings about a screen for each number in *counts*, with that many buttons in a row."""

    def build() -> None:
        with panel(PANEL_7IN, tags=TAGS):
            for number, count in enumerate(counts, start=1):
                with screen(number, "Page"), row():
                    for n in range(count):
                        button(f"L{n}", tag="Bit")

    errors, found = report(build)
    assert errors == ()
    return list(found)


def test_the_advice_to_grow_counts_every_screen() -> None:
    (both,) = _pages(5, 5)
    assert "Or pass grow=1 to each button in it, and they fit." in both
    # With 12 in a row, each would be too narrow for a finger. A row of 3 is not too full.
    for counts in ((5, 12), (5, 3)):
        assert not any("grow=1" in each for each in _pages(*counts))


def test_the_advice_to_grow_counts_every_container() -> None:
    def tile(name: str) -> None:
        button(name, tag="Bit")

    def fill() -> None:
        with row():
            for n in range(5):
                tile(f"A{n}")
        with row(grow=1), column(width=300, height=180, gap=12):
            for n in range(3):
                tile(f"B{n}")

    found = warned(fill)
    assert ["the row" in each for each in found] == [True, False]
    assert not any("grow=1" in each for each in found)


def test_the_advice_to_grow_leaves_other_objects_of_the_same_line_alone() -> None:
    def fill() -> None:
        with row():
            for n in range(6):
                (text("Go", width=20) if n == 2 else button("Go", tag="Bit"))

    assert warned(fill)[0].endswith("Or pass grow=1 to each button in it, and they fit.")


PANELS = {
    f"{name}, {way}": size if way == "landscape" else size.portrait
    for name, size in SIZES.items()
    for way in ("landscape", "portrait")
}
FULL: dict[str, Callable[..., object]] = {
    "number": lambda **o: numeric_display("Go", tag="A", **o),
    "number without a label": lambda **o: numeric_display("", tag="A", **o),
    "entry": lambda **o: numeric_entry("Speed", tag="A", limits=(0, 9), **o),
    "lamp": lambda **o: lamp("Running", tag="Bit", **o),
    "button": lambda **o: button("Remote", tag="Bit", **o),
    "short button": lambda **o: button("Go", tag="Bit", **o),
}


@pytest.mark.parametrize("size", PANELS)
def test_who_follows_the_advice_to_grow_gets_no_warning(size: str) -> None:
    advised = 0
    for each in product(FULL.values(), range(2, 9), (row, column)):
        found = warned(partial(_several, *each), size=PANELS[size])
        if any("Or pass grow=1 to " in text for text in found):
            advised += 1
            assert warned(partial(_several, *each, grow=1), size=PANELS[size]) == []
    assert advised


def _several(add: Callable[..., object], count: int, inside: Any, **options: Any) -> None:
    with inside():
        for _ in range(count):
            add(**options)


@pytest.mark.parametrize(
    ("add", "count", "inside"),
    [
        (FULL["number"], 3, nullcontext),
        (lambda **o: lamp("Running", tag="Bit", **o), 5, row),
        (lambda **o: lamp("Stopped", tag="Bit", **o), 5, row),
        (FULL["button"], 5, row),
    ],
)
def test_no_advice_to_grow_if_the_text_is_too_large_for_a_micro(
    add: Callable[..., object], count: int, inside: Any
) -> None:
    (found,) = warned(partial(_several, add, count, inside), size=PANEL_EA3_6IN)
    assert "Remove " in found and "Or pass grow=1 to " not in found
    errors, found = said(partial(_several, add, count, inside, grow=1), PANEL_EA3_6IN)[0]
    assert errors or found


def test_all_advice_to_grow_can_be_followed_together() -> None:
    def fill(both: bool = False, **options: Any) -> None:
        with row():
            for _ in range(5):
                states = {1: "Off", 2: "Hand", 4: "Auto"}
                selector("Mode", tag="A", states=states, look="column", **options)
        with row():
            for _ in range(5):
                button("Go", tag="Bit", **(options if both else {}))

    first, second = warned(fill)
    assert "selector" in first.partition("grow=1")[2] and "grow=1" not in second
    (rest,) = warned(lambda: fill(grow=1))
    assert rest == second
    # Together, the buttons of the selectors would be too low for a finger.
    assert "  Mode (call 2)  " in warned(lambda: fill(True, grow=1))[0]


def test_no_advice_to_grow_if_a_window_would_cover_a_stop() -> None:
    def build(stop: str, **options: Any) -> list[str]:
        def both() -> None:
            with panel(PANEL_7IN, tags=TAGS):
                with screen(1, "Main"), row():
                    for _ in range(4):
                        button("Go", tag="Bit", **options)
                    button("Stop", tag="Bit", role=stop, **options)
                with popup(2, "Window", tag="Bit2", over=1, modal=False):
                    lamp("Pump", tag="Bit", width=700)

        errors, found = report(both)
        assert errors == ()
        return list(found)

    assert "grow=1" in build("secondary")[0] and build("secondary", grow=1) == []
    (found,) = build("stop")
    assert "grow=1" not in found
    assert "the window covers button" in build("stop", grow=1)[0]


# The advice about two objects that overlap


STACKS = ("stack", "circle below")


@contextmanager
def _row_in_the_bar(**options: Any) -> Generator[None]:
    with title_bar(), row(width=200, height=200, **options):
        yield


class Put(NamedTuple):
    """An object, the block that it is in, and which of the two have ``at=`` and ``on_top=True``.

    The kind "drawing" is a lamp with a drawing and a label, which are two objects on a CM5. The block "circle below"
    is a stack that also has a circle below the object.
    """

    kind: str
    block: str = "screen"
    at: bool = False
    on_top: bool = False
    block_on_top: bool = False
    y: int = 0
    visible: Any = "Bit2"

    def add(self, name: str) -> None:
        area = (0, self.y, 800, 200)
        own: dict[str, Any] = {"on_top": True} if self.on_top else {}
        if self.at:
            own["at"] = area
        elif self.block not in STACKS:
            own |= {"width": 200, "height": 200}
        outer: Any = {"on_top": self.block_on_top}
        blocks = {
            "screen": nullcontext,
            "title_bar": title_bar,
            "row in the bar": lambda: _row_in_the_bar(**outer),
            "column": lambda: column(at=area, **outer),
            "stack": lambda: stack(at=area, **outer),
            "circle below": lambda: stack(at=area, **outer),
        }
        with blocks[self.block]():
            if self.kind in ("box", "circle"):
                any_(self.kind)(**own)
            else:
                look = {"look": "lock"} if self.kind == "drawing" else {}
                any_(self.word)(name, tag="Bit", visible=self.visible, **look, **own)
            if self.block == "circle below":
                circle()

    @property
    def word(self) -> str:
        """What a message calls the object."""
        return "lamp" if self.kind == "drawing" else self.kind


PUTS = [
    *(
        Put(kind, block, at=block == "screen")
        for kind in ("box", "button", "drawing")
        for block in ("screen", "title_bar", "row in the bar", "column", *STACKS)
        if (kind, block) != ("box", "circle below")
    ),
    *(Put("lamp", block, at=block == "screen") for block in ("screen", *STACKS)),
    *(Put(kind, "screen", at=True, on_top=True) for kind in ("box", "button", "drawing")),
    *(Put(kind, "stack", block_on_top=True) for kind in ("box", "button", "drawing")),
    *(Put(kind, "title_bar", on_top=True) for kind in ("box", "button")),
]


def _overlaps(puts: Iterable[Put], size: PanelSize = PANEL_7IN) -> list[str]:
    """Return the errors, and the warnings about an overlap."""
    errors, found = said(lambda: [put.add(f"Object {n}") for n, put in enumerate(puts)], size)[0]
    return [*errors, *(each for each in found if " overlaps " in each)]


def _after(puts: Iterable[Put], n: int, steps: Iterable[str]) -> list[Put]:
    """Return *puts* after the author has done *steps*, which are about the object *n* or the circle below it."""
    puts = list(puts)
    for step in steps:
        put = puts[n]
        if "out of its stack" in step and put.block == "circle below":
            puts[n] = put._replace(block="stack")
            puts.insert(n, Put("circle", y=put.y))
        elif "out of its stack" in step:
            puts[n] = put._replace(block="screen", block_on_top=False)
        elif "with at=" in step:
            puts[n] = put._replace(at=True)
        elif step.startswith("call "):
            puts.insert(0, puts.pop(n))
            n = 0
        elif step == "remove on_top=True":
            puts[n] = put._replace(on_top=False, block_on_top=False)
        else:
            assert step == RISE, step
            stacked = put.block in STACKS
            puts[n] = put._replace(on_top=not stacked, block_on_top=stacked)
    return puts


RISE = "set on_top=True"


def _followed(puts: list[Put], warning: str) -> list[list[Put]]:
    """Return *puts* after the author has followed the advice of *warning*, or [] if it has none.

    The author can understand the words "the box" in two ways if both are boxes.
    """
    start, _, advice = warning.partition("Move one of them.")
    if found := re.search(rf"{RISE} on (the stack of )?(the other|the|this) (\w+)", advice):
        about = [n for n, put in enumerate(puts) if put.word == found[3]]
        if len(about) == 2 and (named := re.search(r'"Object (\d)".* overlaps ', start)):
            about = [1 - int(named[1]) if "other" in found[2] else int(named[1])]
        about = [n for n in about if (puts[n].block in STACKS) == bool(found[1])]
        assert about, warning
        return [_after(puts, n, [RISE]) for n in about]
    if found := re.search(r" Or (.+), so that the (\w+) lies behind", advice):
        steps = re.split(r", | and ", found[1])
        kinds = [put.kind if found[2] == "box" else put.block.split()[0] for put in puts]
        return [_after(puts, n, steps) for n, kind in enumerate(kinds) if kind == found[2]]
    assert advice == "", advice
    return []


def _every_change(puts: list[Put]) -> Iterator[list[Put]]:
    """Yield *puts* after each thing that an advice about an overlap can say."""
    for n, put in enumerate(puts):
        yield _after(puts, n, [RISE])
        if put.kind == "box" or put.block == "circle below":
            out = ["take it out of its stack"] if put.block in STACKS else []
            yield _after(
                puts, n, [*out, "place it with at=", "call it first", "remove on_top=True"]
            )


@pytest.mark.usefixtures("installed")
@pytest.mark.parametrize("second", PUTS, ids=str)
def test_who_follows_the_advice_about_an_overlap_gets_no_warning(second: Put) -> None:
    for first in PUTS:
        # The two have no common tag, so pycmore cannot know whether they show together.
        pairs = [[first._replace(visible=when("A", "==", 1)), second]]
        if "drawing" in (first.kind, second.kind):
            pairs.append([first, second._replace(y=150)])  # The label of the first one is free.
        for puts in pairs:
            for warning in _overlaps(puts):
                if followed := _followed(puts, warning):
                    assert [] in map(_overlaps, followed), (puts, warning)
                elif "Both show a state" not in warning:
                    # For two drawings that show together there is no advice if the lower one has a label or is in a
                    # stack. `on_top=True` could help, but only where it hides no label and no button.
                    assert [] not in map(_overlaps, _every_change(puts)), (puts, warning)


def test_who_follows_the_advice_about_a_place_on_a_micro_gets_no_warning() -> None:
    puts = [
        Put(kind, block, at=block == "screen")
        for kind in ("button", "lamp")
        for block in ("screen", "title_bar", "column", "stack")
    ]
    for first, second in product(puts, puts):
        if first.block == second.block == "title_bar":
            continue  # The bar puts them side by side.
        errors, warnings = said(lambda one=first, two=second: _add(one, two), PANEL_EA3_6IN)[0]
        places = [each for each in warnings if "EA1-PGM warns that they may not work" in each]
        assert errors == () and len(places) == 1, (first, second)
        assert ("A press there works only the upper one." in places[0]) == (
            first.kind == second.kind == "button"
        )
        one, two = (
            put._replace(visible=when("A", "==", n)) for n, put in enumerate((first, second))
        )
        errors, warnings = said(lambda one=one, two=two: _add(one, two), PANEL_EA3_6IN)[0]
        assert errors == () and not [each for each in warnings if "EA1-PGM" in each]


def _add(*puts: Put) -> None:
    for n, put in enumerate(puts):
        put.add(f"Object {n}")


@pytest.mark.parametrize("block", [title_bar, partial(stack, at=(0, 0, 200, 200))])
def test_no_error_advises_at_where_it_is_an_error(block: Any) -> None:
    calls: list[Callable[[], object]] = [
        lambda: any_("lamp")("L", tag="Bit", x=1),
        lambda: any_("lamp")("L", tag="Bit", qqq=1),
        lambda: lamp("L", tag="Bit", settings={"rect": 1}),
        lambda: line(settings={"angle": 45}),
    ]

    def fill(call: Callable[[], object], inside: Any) -> None:
        with inside():
            call()

    for call in calls:
        (outside,) = said(partial(fill, call, row))[0].errors
        assert re.search(r"\bat\b", outside.partition(": ")[2].partition(": ")[2])
        problem = said(partial(fill, call, block))[0].errors[0]
        assert not re.search(r"\bat\b", problem.partition(": ")[2].partition(": ")[2]), problem


# The texts of a button


def test_a_button_with_off_says_that_the_first_argument_is_that_text() -> None:
    problem = error(lambda: any_("button")("Auto", tag="Bit", on="Auto", off="Manual"))
    assert problem.endswith(
        "off= is not an argument of button. The first argument is the text while the tag is off, and on= is the "
        'text while it is on. Write button("Manual", on="Auto", ...).'
    )
    assert said(lambda: button("Manual", tag="Bit", on="Auto"))[0].errors == ()
    # The text that is missing is the one in the advice.
    (problem,) = said(lambda: any_("button")(tag="Bit", on="Auto", off="Manual"))[0].errors
    assert 'Write button("Manual", on="Auto", ...).' in problem
    (problem,) = said(lambda: any_("button")("Hand", tag="Bit", off="Off"))[0].errors
    assert 'Write button("Off", on="Hand", ...).' in problem


# A container that is not high enough


def _loops(rows: int, *, headings: bool = True, entry: bool = True, **options: Any) -> None:
    """Add a table with an actual value and a setpoint in each row."""
    actual, setpoint = ("", "") if headings else ("Actual", "Setpoint")
    if headings:
        with row():
            for heading in ("Loop", "Actual", "Setpoint"):
                text(heading)
    with grid(3):
        for n in range(rows):
            text(f"Loop {n}")
            numeric_display(actual, tag="A", **options)
            if entry:
                numeric_entry(setpoint, tag="A", limits=(0, 100), **options)
            else:
                numeric_display(setpoint, tag="A", **options)


def _readings(rows: int, **options: Any) -> None:
    with grid(3):
        for n in range(3 * rows):
            numeric_display(f"Tank {n}", tag="A", **options)


@pytest.mark.parametrize("size", [PANEL_EA3_4IN, PANEL_4IN])
def test_labels_in_place_of_headings_make_room_for_a_row(size: PanelSize) -> None:
    (warning,) = warned(partial(_loops, 3), size=size)
    assert " needs 196 pixels of height and has 164. " in warning
    assert warning.endswith(
        "Remove 32 pixels. Only 2 of its 3 rows fit. You can put the others on another screen. Or remove the "
        "headings above it and pass each heading as the label of its objects, and they fit."
    )
    assert warned(partial(_loops, 3, headings=False), size=size) == []
    assert warned(partial(_loops, 2), size=size) == []


@pytest.mark.parametrize("size", PANELS)
def test_who_follows_the_advice_for_a_full_grid_gets_no_warning(size: str) -> None:
    seen = set()
    for rows, entry, headings, height in product(
        range(2, 10), (True, False), (True, False), (None, 60, 90)
    ):
        options = {} if height is None else {"height": height}
        table = partial(_loops, entry=entry, **options)
        found = warned(partial(table, rows, headings=headings), size=PANELS[size])
        for full in [each for each in found if " grid " in each]:
            if found := re.search(r"Only (\d+) of its \d+ rows? fits?\.", full):
                seen.add("rows")
                fewer = partial(table, int(found[1]), headings=headings)
                assert not any(" of height" in t for t in warned(fewer, size=PANELS[size]))
            if "remove the headings" in full:
                seen.add("headings")
                assert warned(partial(table, rows, headings=False), size=PANELS[size]) == []
            if found := re.search(r"pass height=(\d+)", full):
                seen.add("height")
                lower = partial(_loops, rows, headings=headings, entry=entry, height=int(found[1]))
                assert warned(lower, size=PANELS[size]) == []
    assert "rows" in seen


@pytest.mark.parametrize("size", [PANEL_EA3_4IN, PANEL_4IN, PANEL_EA3_6IN, PANEL_7IN])
def test_a_smaller_font_and_grow_make_room_for_a_row(size: PanelSize) -> None:
    advised = 0
    for rows in range(3, 10):
        for warning in warned(partial(_readings, rows), size=size):
            if found := re.search(r'and font=Font\("Arial", (\d+), bold=True\)', warning):
                advised += 1
                font = Font("Arial", int(found[1]), bold=True)
                assert warned(partial(_readings, rows, grow=1, font=font), size=size) == []
                assert said(partial(_readings, rows, grow=1), size)[0].errors
    assert advised


def test_a_smaller_height_makes_room_only_above_the_size_of_a_finger() -> None:
    def fill(add: Any, height: int) -> None:
        with grid(3):
            for _ in range(9):
                add("Go", height=height)

    reading, press = partial(numeric_display, tag="A"), partial(button, tag="Bit")
    (warning,) = warned(partial(fill, reading, 70), size=PANEL_EA3_4IN)
    assert warning.endswith("Or pass height=60 to each numeric_display in it, and they fit.")
    assert warned(partial(fill, reading, 60), size=PANEL_EA3_4IN) == []

    def four(height: int) -> None:
        with grid(3):
            for _ in range(12):
                press("Go", height=height)

    assert not any("pass height=" in each for each in warned(partial(four, 70), size=PANEL_EA3_4IN))


@pytest.mark.parametrize("size", [PANEL_EA3_4IN, PANEL_4IN, PANEL_EA9_6IN, PANEL_7IN])
@pytest.mark.parametrize("others", [1, 2])
def test_a_smaller_height_is_only_for_the_objects_that_are_higher(
    size: PanelSize, others: int
) -> None:
    def fill(height: int) -> None:
        button("Big", tag="Bit", height=height)
        for n in range(others):
            button(f"S{n}", tag="Bit")

    advised = set()
    for height in range(60, size.height, 10):
        for warning in warned(partial(fill, height), size=size):
            if found := re.search(
                r"Or lower each height= above (\d+) to \1 \(button\), and", warning
            ):
                advised.add(int(found[1]))
                assert warned(partial(fill, int(found[1])), size=size) == []
    # On the panel of 6 inches, two buttons leave 28 pixels for the third one.
    assert len(advised) == (0 if size is PANEL_EA9_6IN and others == 2 else 1)


def test_labels_in_place_of_headings_leave_room_for_a_finger() -> None:
    def fill(height: int, *, labels: bool) -> None:
        names = ("A", "B", "C")
        if not labels:
            with row():
                for name in names:
                    text(name)
        with grid(3):
            for n in range(9):
                label = names[n % 3] if labels else ""
                if n == 1:
                    button("Go", tag="Bit", height=height, label=label or None)
                else:
                    numeric_display(label, tag="A")

    # The label takes 21 pixels of the button.
    for height in range(50, 90, 5):
        advised = any(
            "Or remove the headings" in each
            for each in warned(partial(fill, height, labels=False), size=PANEL_EA3_4IN)
        )
        assert not advised or warned(partial(fill, height, labels=True), size=PANEL_EA3_4IN) == []


def test_the_advice_joins_the_names_of_three_functions() -> None:
    def fill(height: int) -> None:
        button("A", tag="Bit", height=height)
        lamp("B", tag="Bit", height=height)
        numeric_display("C", tag="A", height=height)

    (warning,) = warned(partial(fill, 90), size=PANEL_EA3_4IN)
    assert "to each button, lamp and numeric_display in it, and they fit." in warning


def test_the_search_for_a_height_builds_the_screen_a_few_times(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fill() -> None:
        with grid(5):
            for _ in range(40):
                button("Go", tag="Bit", height=200)

    built, result = [], _advice._result  # noqa: SLF001
    monkeypatch.setattr(_advice, "_result", lambda *args: built.append(1) or result(*args))
    (warning,) = warned(fill, size=PANEL_15IN)
    assert "Or pass height=" in warning
    assert len(built) < 30


def test_an_advice_keeps_the_letters_italic() -> None:
    style = Style(font=Font("Arial", 40, bold=True, italic=True))
    errors = said(partial(numeric_display, "", tag="A", height=40, style=style), PANEL_7IN)[
        0
    ].errors
    assert re.search(r'Font\("Arial", \d+, bold=True, italic=True\) fits', errors[0])


@pytest.mark.parametrize("size", [PANEL_EA3_4IN, PANEL_4IN, PANEL_7IN])
@pytest.mark.parametrize("label", ["", "Tank"])
def test_a_smaller_font_for_a_number_that_is_too_high_fits(size: PanelSize, label: str) -> None:
    fonts = set()
    for height in range(20, 80):
        fill = partial(numeric_display, label, tag="A", height=height)
        errors = said(fill, size)[0].errors
        if not errors:
            continue
        assert "Make it at least " in errors[0]
        if found := re.search(r'Font\("Arial", (\d+), bold=True\) fits\.', errors[0]):
            fonts.add(int(found[1]))
            font = Font("Arial", int(found[1]), bold=True)
            assert said(partial(fill, style=Style(font=font)), size)[0].errors == ()
            whole = replace(PLANT_LIGHT, value_font=font)
            with panel(size, tags=TAGS, theme=whole), screen(1, "Test"):
                fill()
    assert fonts and min(fonts) >= 12
