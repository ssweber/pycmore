"""Test what a user needs on the first day: calls without a label, and what the messages advise."""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from functools import partial
from itertools import product
from typing import Any

import pytest

from pycmore.ea9._arguments import MEANT
from pycmore.ea9._calls import KINDS, Common
from pycmore.ea9._schema import Frame
from pycmore.ea9.build import PANEL_EA3_4IN, PANEL_EA3_6IN, PanelSize
from pycmore.screens import (
    PANEL_4IN,
    PANEL_7IN,
    Font,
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
    switch,
    text,
    valve,
    when,
)
from pycmore.tags import Tag, TagDataType

from .ea9_reports import Report, report
from .test_ea9_feel import EACH_FORM, _good, _parameters, _values
from .test_ea9_sizes import framed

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
        found, (obj,) = said(lambda: _call(function, form, ""), SIZES[size], **options)
        assert found.errors == () and set(found.warnings) <= set(labeled.warnings)
        assert obj.shown_label() is None and obj.label.text is None
        assert obj.rect.height >= min(60, before[0].rect.height)
        if function != "trend":  # Its height depends on the screen.
            assert obj.rect.height <= before[0].rect.height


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
    else:
        assert advice.startswith(("Only ", f"{function} accepts ")), advice


@pytest.mark.parametrize("size", ["7 inch", "EA3-T4CL"])
@pytest.mark.parametrize("name", EACH_FORM)
def test_pycmore_accepts_what_it_advises(name: str, size: str) -> None:
    function, form = EACH_FORM[name]
    kind, good = KINDS[function], _good(function, form)
    settings = {path for cls in kind.classes for path in kind.settings(cls)}
    tried = {*MEANT, *settings, *(path.rpartition(".")[2] for path in settings)}
    tried |= {argument for own in OWN.values() for argument in own}
    tried -= {*OWN[function], *SHARED}

    def told(inside: Any, *calls: dict[str, Any]) -> tuple[str, ...]:
        """Return the errors and the warnings about *calls* in one screen."""

        def add() -> None:
            with inside():
                for call in calls:
                    kind.function(**{**good, **call})

        found = said(add, SIZES[size], tags=None)[0]
        return (*found.errors, *found.warnings)

    def accepts(inside: Any, argument: str, call: dict[str, Any]) -> bool:
        # A problem or a warning about the argument starts with its name.
        about = re.compile(rf"(: |\) |has ){re.escape(argument)}(=| is | has )")
        found = [each for each in told(inside, call) if about.search(each)]
        # It can say what else the call needs.
        return all("It needs a tag. Add" in each or "looks the same" in each for each in found)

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
        (lambda: any_("lamp")("S", tag="Bit", font=1), "lamp accepts label,"),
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
    return (
        f"{function} accepts {', '.join(OWN[function])}, and also what every object accepts: "
        f"{', '.join(SHARED)}. "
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
    assert re.search(r'button "Go" \(Bit\) \(called from .*\) is 160 x 20 pixels\.', warning)
    assert warning.endswith(
        ' The same line of code does this 3 times: button "Go" (Bit), button "Jog" (Bit) and button '
        '"Stop" (Bit).'
    )


def test_a_warning_about_many_objects_always_names_the_stop() -> None:
    def fill() -> None:
        with grid(5):
            for n in range(20):
                role = "stop" if n == 15 else "neutral"
                button(f"B{n}", tag="Bit", role=role, width=70, height=20)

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
    (warning,) = [str(each.message) for each in caught]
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
        ((0, 0, 160, 58), (0, 100, 160, 24)),  # Too small for a finger.
        ((700, 0, 160, 80), (790, 100, 160, 80)),  # Outside the panel.
    ],
)
def test_a_stop_with_other_numbers_has_its_own_warning(places: Any) -> None:
    def fill() -> None:
        for name, at in zip(("Jog", "Stop"), places, strict=True):
            button(name, tag=f"{name}_Bit", role="stop" if name == "Stop" else "neutral", at=at)

    jog, stop = warned(fill, tags=None)
    assert '"Jog"' in jog and '"Stop"' not in jog
    assert '"Stop"' in stop and '"Jog"' not in stop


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


def test_each_button_that_toggles_has_a_warning_about_its_tag() -> None:
    def fill() -> None:
        with row():
            for tag in ("Bit", "Bit2", "Pump Run"):
                button(tag, tag=tag, action="toggle")

    found = warned(fill)
    assert [re.findall("toggles '([^']*)'", each) for each in found] == [
        ["Bit"],
        ["Bit2"],
        ["Pump Run"],
    ]


def test_different_addresses_do_not_become_one_warning() -> None:
    tags = [Tag("A1", T.DISCRETE, address="C1"), Tag("A2", T.DISCRETE, address="C1")]
    tags += [Tag("B1", T.DISCRETE, address="C2"), Tag("B2", T.DISCRETE, address="C2")]
    tags = [_click(tag) for tag in tags]
    found = warned(lambda: _lamps("A1", "A2", "B1", "B2"), tags=tags)
    assert len(found) == 2 and not any("times" in text for text in found)


def _click(tag: Tag) -> Tag:
    from pycmore import click_tag  # noqa: PLC0415

    return click_tag(tag.tag_name, tag.address)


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
        assert not any("grow" in text for text in found)


def test_no_advice_to_grow_if_only_other_objects_would_gain() -> None:
    def fill() -> None:
        with row():
            switch("Run", tag="Bit")
            with group("At", at=(300, 0, 100, 400)):
                button("Go", tag="Bit", width=200)

    assert not any("grow" in text for text in warned(fill))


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
        assert not any("grow" in each for each in _pages(*counts))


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
    assert ["row" in each for each in found] == [True, False]
    assert not any("grow" in each for each in found)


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
        if any("grow=1" in text for text in found):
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
    assert "Remove " in found and "grow" not in found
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
    assert "selector" in first.partition("grow=1")[2] and "grow" not in second
    (rest,) = warned(lambda: fill(grow=1))
    assert rest == second
    # Together, the buttons of the selectors would be too low for a finger.
    assert 'selector "Mode"' in warned(lambda: fill(True, grow=1))[0]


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

    assert "grow=1" in build("neutral")[0] and build("neutral", grow=1) == []
    (found,) = build("stop")
    assert "grow" not in found
    assert "the window covers button" in build("stop", grow=1)[0]
