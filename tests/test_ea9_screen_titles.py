"""Tests of the arguments that name a screen by its title: `to=`, `back=` and `next=`."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, get_type_hints

import pytest

from pycmore.ea9 import _settings, build
from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._calls import Call
from pycmore.ea9._panels import PANEL_7IN, PANEL_EA3_4IN
from pycmore.ea9.build import (
    Panel,
    Screen,
    group,
    pages,
    row,
    screen_button,
    screen_list,
    stack,
    text,
    title_bar,
)
from pycmore.ea9.kinds import ChangeScreen, ScreenSelector
from pycmore.ea9.micro import write_micro
from pycmore.ea9.project import write_ea9

from .ea9_reports import report

# The number of each screen of `plant`, by each title that finds it.
NUMBERS = {"Overview": 3, "Pumps": 10, "Pumps 1 of 2": 10, "Pumps 2 of 2": 11, "Alarms": 7}
SIZES = pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["7", "micro"])


def plant(size: Any, to: Callable[[str], Any]) -> Any:
    """Return a panel whose calls get ``to(title)`` for each screen that they lead to."""
    with Panel(size) as hmi:
        with Screen(3, "Overview", next=to("Alarms")):
            with title_bar():
                screen_button("Home", to=to("Overview"))
            with row():
                screen_button("Pumps", to=to("Pumps"))
                with group("More"):
                    screen_button("Last pumps", to=to("Pumps 2 of 2"))
                with stack():
                    screen_button("Alarms", to=to("Alarms"))
        for part in pages(
            "Pumps", ["A", "B"], per_screen=1, start=10, back=to("Overview"), next=to("Alarms")
        ):
            text(part[0])
        with Screen(7, "Alarms", back=to("Overview")):
            screen_button("Pumps", to=to("Pumps"))
            if not size.micro:  # A C-more Micro has no list of screens.
                screen_list(to=[to("Alarms"), 3, to("Pumps")])
    return hmi


def targets(hmi: Any) -> dict[tuple[int, str], Any]:
    """Return the screen of each button and the screens of each list."""
    return {
        (page.number, obj.name): obj.screen if isinstance(obj, ChangeScreen) else obj.screens
        for page in hmi.screens
        for obj in page.objects
        if isinstance(obj, ChangeScreen | ScreenSelector)
    }


def problems(fill: Callable[[], Any], size: Any = PANEL_7IN) -> list[str]:
    """Return the problems of a panel, each without the call and its line."""

    def build_panel() -> None:
        with Panel(size):
            fill()

    errors = report(build_panel).errors
    parts = [error.partition(f" at {__file__}:") for error in errors]
    assert all(line for _, line, _ in parts), errors
    return [rest.partition(": ")[2] or rest for _, _, rest in parts]


def two_screens(call: Callable[[], None]) -> Callable[[], None]:
    """Return what adds the screens "Overview", with *call* on it, and "Pumps"."""

    def fill() -> None:
        with Screen(1, "Overview"):
            call()
        with Screen(2, "Pumps"):
            pass

    return fill


@SIZES
def test_titles_give_the_same_panel_as_numbers(size: Any, tmp_path: Path) -> None:
    found = []
    for folder, to in (("titles", str), ("numbers", NUMBERS.__getitem__)):
        hmi = plant(size, to)
        pictures = [path.read_bytes() for path in hmi.save_preview(tmp_path / folder)]
        file = tmp_path / f"{folder}{'.mgp' if size.micro else '.eap9'}"
        if size.micro:
            write_micro(file, hmi)
        else:
            write_ea9(file, hmi)
        # The names of the calls do not count for ==, and `write_ea9` shows them in its errors.
        calls = [getattr(obj, "added_by", None) for page in hmi.screens for obj in page.objects]
        found.append((hmi.screens, calls, pictures, file.read_bytes()))

    assert found[0] == found[1]


def test_each_object_has_the_number() -> None:
    assert targets(plant(PANEL_7IN, str)) == {
        (3, "SB_Home"): 3,
        (3, "SB_Pumps"): 10,
        (3, "SB_Last_pumps"): 11,
        (3, "SB_Alarms"): 7,
        (3, "SB_Next"): 7,
        (10, "SB_Back"): 3,
        (10, "SB_Next"): 11,
        (11, "SB_Back"): 10,
        (11, "SB_Next"): 7,
        (7, "SB_Back"): 3,
        (7, "SB_Pumps"): 10,
        (7, "SS"): (7, 3, 10),
    }


def test_a_button_to_its_own_screen_is_current() -> None:
    def looks(overview: Any, first: Any, second: Any) -> list[Any]:
        with Panel(PANEL_7IN) as hmi:
            with Screen(1, "Overview"):
                screen_button("Overview", to=overview)
            for _ in pages("Pumps", ["A", "B"], per_screen=1, start=10):
                screen_button("First", to=first)
                screen_button("Second", to=second)
        buttons = [o for page in hmi.screens for o in page.objects if isinstance(o, ChangeScreen)]
        return [obj.content.back_color for obj in buttons if obj.name not in ("SB_Back", "SB_Next")]

    found = looks("Overview", "Pumps", "Pumps 2 of 2")

    assert found == looks(1, 10, 11) == looks("Overview", "Pumps 1 of 2", 11)
    current, secondary = found[0], found[2]
    assert current != secondary
    assert found == [current, current, secondary, secondary, current]


@pytest.mark.parametrize("argument", ["back", "next"])
@pytest.mark.parametrize("pumps", [["A"], ["A", "B"]])
def test_back_to_the_screen_itself_is_a_warning(argument: str, pumps: list[str]) -> None:
    titles = ["Pumps"] if len(pumps) == 1 else ["Pumps 1 of 2", "Pumps 2 of 2"]
    title = titles[0 if argument == "back" else -1]

    def fill() -> None:
        options: Any = {argument: title}
        with Panel(PANEL_7IN):
            for _ in pages("Pumps", pumps, per_screen=1, start=10, **options):
                pass

    errors, (warned,) = report(fill)
    assert errors == ()
    assert f'"{title}": {argument}= is the screen itself. Pass another screen.' in warned


def test_a_wrong_title_is_an_error_with_the_line_and_the_nearest_title() -> None:
    def fill() -> None:
        with Panel(PANEL_7IN):
            with Screen(1, "Overview"):
                screen_button("Pumps", to="Pmups")
            with Screen(2, "Pumps", back="overview"):
                pass

    line = fill.__code__.co_firstlineno
    assert report(fill).errors == (
        f'Screen 1 "Overview": screen_button "Pumps" at {__file__}:{line + 3}: to is \'Pmups\'. There is no '
        "screen with that title. Did you mean 'Pumps'?",
        f"Screen 2 \"Pumps\": the back= button at {__file__}:{line + 4}: back is 'overview'. There is no "
        "screen with that title. Did you mean 'Overview'?",
    )


@pytest.mark.parametrize(
    ("to", "problem"),
    [
        ("PUMPS", "to is 'PUMPS'. There is no screen with that title. Did you mean 'Pumps'?"),
        ("Pumps ", "to is 'Pumps '. There is no screen with that title. Did you mean 'Pumps'?"),
        (
            "Settings",
            "to is 'Settings'. There is no screen with that title. Pass the title of a screen of this panel, or its number.",
        ),
        (
            "",
            "to is ''. There is no screen with that title. Pass the title of a screen of this panel, or its number.",
        ),
        (
            "2",
            "to is '2'. There is no screen with that title. For the screen with the number 2, pass 2 "
            "without quotes.",
        ),
    ],
)
def test_a_title_must_match_exactly(to: str, problem: str) -> None:
    assert problems(two_screens(lambda: screen_button("Go", to=to))) == [problem]


@pytest.mark.parametrize(
    ("to", "found"),
    [
        (
            ["Overview", "Pupms", "Tnks"],
            [
                "to is ['Overview', 'Pupms', 'Tnks']. There is no screen with the title 'Pupms'. Did you mean "
                "'Pumps'?",
                "to is ['Overview', 'Pupms', 'Tnks']. There is no screen with the title 'Tnks'. Pass the title of a screen of this panel, or its number.",
            ],
        ),
        (
            ["Pumps", 2],
            ["to is ['Pumps', 2]. It has a screen two times. Pass each screen one time."],
        ),
        (
            ["Pumps", "Pumps"],
            ["to is ['Pumps', 'Pumps']. It has a screen two times. Pass each screen one time."],
        ),
    ],
)
def test_the_problems_of_a_list(to: Any, found: list[str]) -> None:
    said = problems(two_screens(lambda: screen_list(to=to)))

    # A tuple stands for the list of the caller.
    assert [text.replace("(", "[").replace(")", "]") for text in said] == found


def test_a_title_of_two_screens_is_an_error_with_their_numbers() -> None:
    def fill() -> None:
        with Screen(1, "Overview"):
            screen_button("Pumps", to="Pumps")
            screen_button("Pumps", to=2)
        with Screen(2, "Pumps"):
            pass
        for _ in pages("Pumps", ["A", "B"], per_screen=1, start=10):
            pass

    assert problems(fill) == [
        "to is 'Pumps'. These screens have that title: 2, 10. Pass the number."
    ]


def test_a_text_with_digits_is_a_title() -> None:
    with Panel(PANEL_7IN) as hmi:
        with Screen(1, "2"):
            screen_button("Go", to="2")
        with Screen(2, "1"):
            pass
    assert targets(hmi) == {(1, "SB_Go"): 1}


@pytest.mark.parametrize("to", ["Raw\nwater", "Raw\r\nwater"])
def test_a_line_break_in_a_title_matches_every_kind_of_line_break(to: str) -> None:
    with Panel(PANEL_7IN) as hmi:
        with Screen(1, "Overview"):
            screen_button("Go", to=to)
        with Screen(2, "Raw\nwater", title_bar=False):
            screen_button("Here", to=to)
    here: Any = hmi.screens[1].objects[-1]

    assert targets(hmi) == {(1, "SB_Go"): 2, (2, "SB_Here"): 2}
    assert here.content.back_color != hmi.screens[0].objects[-1].content.back_color  # type: ignore


def test_the_nearest_title_has_the_line_break_of_the_caller() -> None:
    def fill() -> None:
        with Screen(1, "Raw\nwater", title_bar=False):
            screen_button("Go", to="Raw water")

    (found,) = problems(fill)
    assert found.endswith("Did you mean 'Raw\\nwater'?")


@pytest.mark.parametrize("value", [["Pumps"], ("Pumps",), True, 1.5])
def test_a_value_of_a_wrong_type_is_refused(value: Any) -> None:
    def fill() -> None:
        with Screen(1, "Overview", back=value):
            screen_button("Go", to=value)

    found = problems(two_screens(lambda: screen_button("Go", to=value)))
    assert found == [f"to is {value!r}. Pass the number or the title of a screen."]
    back = report(lambda: _in_a_panel(fill)).errors
    assert any(f"back is {value!r}. Pass the number or the title" in error for error in back)


def _in_a_panel(fill: Callable[[], None]) -> None:
    with Panel(PANEL_7IN):
        fill()


def test_a_call_can_have_two_arguments_with_titles() -> None:
    def jump(*, to: Any, over: Any) -> None:
        call = Call("screen_list", None, {})
        call.screen("to", to, "button_columns")
        call.screen("over", over, "screens", several=True)
        call.default("all_screens", False)
        call.place("secondary")

    def one_panel(to: Any, over: Any) -> tuple[Any, ...]:
        with Panel(PANEL_7IN) as hmi:
            two_screens(lambda: jump(to=to, over=over))()
        return hmi.screens

    with pytest.raises(LayoutError) as caught:
        one_panel("Pmps", ["Overview", "Tnks"])

    obj: Any = one_panel("Pumps", ["Pumps", 1])[0].objects[-1]
    assert (obj.button_columns, obj.screens) == (2, (2, 1))
    assert one_panel("Pumps", ["Pumps", 1]) == one_panel(2, [2, 1])
    first, second = caught.value.problems
    assert "to is 'Pmps'" in first and "over is ('Overview', 'Tnks')" in second


def test_a_screen_with_a_problem_is_still_found() -> None:
    def fill() -> None:
        with Screen(1, "Overview"):
            screen_button("Pumps", to="Pumps")
        with Screen(2, "Pumps"):
            screen_button("Overview", to="Overview", width=0)

    (found,) = problems(fill)
    assert "width" in found


def test_a_bad_number_of_the_other_screen_is_the_only_problem() -> None:
    bad: Any = [2]
    for number in (bad, "2", 0, 1.5):

        def fill(number: Any = number) -> None:
            with Screen(1, "Overview"):
                screen_button("Pumps", to="Pumps")
            with Screen(number, "Pumps", back="Overview"):
                pass

        assert [text for text in problems(fill) if "whole number" not in text] == []


def test_a_missing_screen_is_not_reported_as_a_wrong_title() -> None:
    def broken() -> None:
        with Panel(PANEL_7IN):
            with Screen(1, "Overview"):
                screen_button("Pumps", to="Pumps")
            for _ in pages("Pumps", ["A", "B"], per_screen=1, start=10):
                break
            Screen(20, "Tanks")

    def ended() -> None:
        with Panel(PANEL_7IN):
            with Screen(1, "Overview"):
                screen_button("Pumps", to="Pumps")
            text("In no screen")

    for fill in (broken, ended):
        errors = report(fill).errors
        assert errors and not any("There is no screen" in error for error in errors)


def test_no_object_has_a_wrong_number_before_the_panel_closes(tmp_path: Path) -> None:
    with Panel(PANEL_7IN) as hmi:
        with Screen(1, "Overview"):
            screen_button("Pumps", to="Pumps")
        open_screens = hmi.screens
        assert targets(hmi) == {(1, "SB_Pumps"): None}
        with Screen(2, "Pumps"):
            pass

    assert targets(hmi) == {(1, "SB_Pumps"): 2}
    with pytest.raises(
        ValueError, match="screen is None. Pass the number of a screen. If you passed a title"
    ):
        write_ea9(tmp_path / "a.eap9", open_screens)


def test_settings_cannot_replace_a_title() -> None:
    found = problems(two_screens(lambda: screen_button("Go", to="Pumps", settings={"screen": 1})))

    assert len(found) == 1 and "settings['screen'] sets a field that to= decides." in found[0]


def test_a_title_finds_only_screens_of_the_same_panel() -> None:
    with Panel(PANEL_7IN), Screen(1, "Pumps"):
        pass
    with pytest.raises(LayoutError, match="There is no screen with that title"):
        with Panel(PANEL_7IN), Screen(1, "Overview"):
            screen_button("Pumps", to="Pumps")


@pytest.mark.parametrize("function", [Screen.__init__, pages])
def test_back_and_next_have_the_type_of_to(function: Any) -> None:
    hints = get_type_hints(function, vars(build))

    assert hints["back"] == hints["next"] == int | str | None
    assert get_type_hints(screen_button, localns=vars(_settings))["to"] == int | str
