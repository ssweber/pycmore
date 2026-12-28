"""What a tidy script of `write_script` makes of the places and the texts of an old project."""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9 import _advice, _blocks
from pycmore.ea9._object import Caption, StyledObject
from pycmore.ea9._rect import Rect
from pycmore.ea9._script import made_script
from pycmore.ea9.kinds import ShowPopupWindow
from pycmore.ea9.kinds.buttons import ButtonAction, PushButton
from pycmore.ea9.micro import ScreenProject
from pycmore.ea9.objects import ChangeScreen, NumericDisplay, Screen, StaticText
from pycmore.ea9.themes import STATES
from pycmore.screens import PANEL_EA3_4IN, PLANT_LIGHT, Font

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from tests import micro_candidates, old_micro_project, simulator_micro_project  # noqa: E402
from tests.test_ea9_script import (  # noqa: E402
    comments,
    ea9_project,
    project_of,
    push,
    screen_of,
    screens_of,
)


def press(text: str, rect: tuple[int, int, int, int], **options: Any) -> StyledObject:
    """Return a button that sets its tag while the operator presses it."""
    return push(text, rect, **{"action": ButtonAction.MOMENTARY_ON, **options})


BODY = (press("Go", (10, 100, 100, 60)), press("Slow", (130, 100, 100, 60), tag="B"))


def heading(text: str = "LINE 3", size: int = 12, **options: Any) -> StaticText:
    rect = options.pop("rect", Rect(100, 4, 200, 26))
    content = Caption(text=text, font=Font("Arial", size))
    return StaticText("Heading", rect, content=content, **options)


def go(text: str, to: int, rect: tuple[int, int, int, int] = (350, 200, 90, 50), **options: Any):
    face = Caption(text=text, font=Font("Arial", 9))
    return ChangeScreen(f"Go {text} {to}", Rect(*rect), content=face, screen=to, **options)


def tidy(*pages: Any, **options: Any) -> str:
    """Return the script for *pages*, and check that its screens have every button and tag of the old ones."""
    project = replace(project_of(*pages), **options)
    script = made_script(project)
    nothing_lost(project, screens_of(script, project))
    return script.text


def nothing_lost(project: ScreenProject, made: list[Screen]) -> None:
    for old, new in zip(project.screens, made, strict=True):
        assert _used(old) == _used(new), old.title
        for each in new.objects:
            assert isinstance(each, StyledObject)
            assert (
                each.rect.right <= PANEL_EA3_4IN.width and each.rect.bottom <= PANEL_EA3_4IN.height
            )


def _used(page: Screen) -> tuple[Counter[Any], Counter[Any]]:
    """Return the tags and the targets that the objects of *page* use, and how often."""
    objects = [each for each in page.objects if isinstance(each, StyledObject)]
    targets = Counter(
        each.screen % 100 for each in objects if isinstance(each, ChangeScreen) and each.screen
    )
    return Counter(name for each in objects for _, name, _ in each.used_tags()), targets


# The project that somebody placed by hand


def test_the_script_of_an_old_project_has_no_width_and_a_title_bar() -> None:
    project = old_micro_project.project()
    script = made_script(project)
    assert (script.missing, script.problems) == (0, ())
    nothing_lost(project, screens_of(script, project))
    body = script.text.partition("with panel(")[2].partition("alarms = [")[0]
    assert re.findall(r"with screen\((.*)\):", body) == [
        '101, "MIXER 3"',
        '102, "HEATER", back="MIXER 3"',
        '103, "SERVICE"',
        '104, "RECIPE", next="NOTES"',
        '105, "NOTES", title_bar=False',
    ]
    # The operator still reads the word of the old button.
    assert 'with title_bar():\n            screen_button("Zurück", to="MIXER 3")' in body
    # The long text field keeps its width beside the short number.
    assert re.findall(r"\b(?:width|height)=\d+", body) == ["width=220", "width=72"]
    assert "at=" not in body


def test_the_docstring_lists_each_role_that_pycmore_guessed() -> None:
    text = made_script(old_micro_project.project()).text
    roles = re.findall(r'button\("([^"]+)", tag="(\w+)", role="(\w+)"', text)
    assert roles == [
        ("Start", "MIX_START", "start"),
        ("Stop", "MIX_STOP", "stop"),
        ("Start", "PUMP_START", "start"),
        ("Stop", "PUMP_STOP", "stop"),
        ("ON", "HEAT_A", "start"),
        ("OFF", "HEAT_B", "stop"),
        ("Fan ON", "FAN_START", "start"),
        ("Halt", "FAN_STOP", "stop"),
        ("ON", "LIGHT_A", "start"),
        ("OFF", "LIGHT_B", "stop"),
    ]
    top = text.partition('\n"""')[0]
    for name, _, role in roles:
        assert f'- button "{name}": {role}' in top


def _script_of_text(role: str, *, more: int = 0, transparent: bool = False) -> str:
    """Return the script of a text with the colors of *role*. *more* is added to the number of its back color."""
    colors = PLANT_LIGHT.colors(role)
    look = Caption("Held", colors.text, colors.back + more, font=Font("Arial", 12))
    place = Rect(10, 200, 100, 30)
    return tidy((*BODY, StaticText("Word", place, content=look, transparent=transparent)))


@pytest.mark.parametrize("role", [role for role in STATES if role != "light"])
def test_a_text_with_the_colors_of_a_state_gets_its_role(role: str) -> None:
    code = _script_of_text(role)
    assert f'text("Held", role="{role}"' in code
    assert f'- text "Held": {role}' in code
    assert "role=" not in _script_of_text(role, more=1)
    assert "role=" not in _script_of_text(role, transparent=True)


def test_a_black_text_on_white_gets_no_role() -> None:
    assert "role=" not in _script_of_text("light")


def _project(screens: Iterable[Screen], tags: Iterable[Tag]) -> ScreenProject:
    known = {tag.tag_name: tag for tag in tags}
    return ScreenProject(PANEL_EA3_4IN, tuple(screens), known, (), path=Path("old.mgp"))


@pytest.mark.parametrize(
    "project",
    [
        old_micro_project.project(),
        _project(simulator_micro_project.build().screens, simulator_micro_project.TAGS),
        _project(micro_candidates.screens(), micro_candidates.TAGS),
    ],
    ids=["mixer", "simulator", "candidates"],
)
def test_no_tag_and_no_target_is_lost(project: ScreenProject) -> None:
    exact, script = made_script(project, exact=True), made_script(project)
    assert script.missing == exact.missing
    made = (screens_of(exact, project), screens_of(script, project))
    for one, other in zip(*made, strict=True):
        assert _used(one) == _used(other), one.title


# The title and the buttons beside it


def test_the_heading_is_the_title_and_the_script_names_the_old_one() -> None:
    code = tidy((heading("LINE 3"), *BODY), (heading("DRYER"), *BODY, go("Back", 1)))
    assert 'with screen(101, "LINE 3"):' in code
    assert 'with screen(102, "DRYER", back="LINE 3"):' in code
    assert 'The title of the old screen was "Page 1".' in comments(code)
    assert 'The title of the old screen was "Page 2".' in comments(code)
    assert "text(" not in code


def test_a_heading_that_two_screens_have_leaves_their_titles() -> None:
    code = tidy((heading("LINE 3"), *BODY), (heading("LINE 3"), *BODY, go("Back", 1)))
    assert 'with screen(101, "Page 1"' in code
    assert 'with screen(102, "Page 2"' in code
    # The operator still reads the heading.
    assert code.count('text("LINE 3"') == 2


def test_a_screen_without_a_heading_gets_no_title_bar() -> None:
    code = tidy(BODY, (*BODY, go("Back", 1)))
    assert code.count("title_bar=False") == 2
    assert 'screen_button("Back", to="Page 1"' in code


def test_no_title_bar_pushes_an_object_out_of_the_screen() -> None:
    # The widths of a row differ, so each button keeps its size. Four rows have no room below a title bar.
    rows = [
        press(f"{y} {n}", (x, y, width, 58))
        for y in (30, 90, 150, 210)
        for n, (x, width) in enumerate(((10, 80), (100, 220)))
    ]
    # The rows are too high without a title bar too, and a title bar makes that worse.
    code = made_script(project_of((heading("LINE 3", rect=Rect(100, 2, 200, 26)), *rows))).text
    assert "title_bar=False" in code
    assert 'text("LINE 3"' in code


def test_the_script_says_which_part_of_the_title_bar_differs() -> None:
    said = comments(tidy((heading("LINE 3"), *BODY), (heading("DRYER"), *BODY, go("Back", 1))))
    different = "Different in the old project: name was"
    assert f'This is about the title. {different} "Heading".' in said
    assert f'This is about the button Back. {different} "Go Back 1".' in said


def test_a_main_button_keeps_its_text_in_the_title_bar() -> None:
    code = tidy((heading("LINE 3"), *BODY), (heading("DRYER"), *BODY, go("Main", 1)))
    assert "back=" not in code
    assert re.search(
        r'with screen\(102, "DRYER"\):\n(?: +#.*\n)*        with title_bar\(\):\n'
        r'            screen_button\("Main", to="LINE 3"',
        code,
    )


# Widths


def _row_of(*widths: int) -> str:
    """Return the line of each button of a script whose first row has buttons of *widths*."""
    x, buttons = 10, []
    for n, width in enumerate(widths):
        buttons.append(press(f"B{n}", (x, 100, width, 60)))
        x += width + 10
    return tidy(tuple(buttons))


@pytest.mark.parametrize("widths", [(100, 100, 100), (92, 100, 95), (80, 120)])
def test_widths_that_are_alike_grow(widths: tuple[int, ...]) -> None:
    code = _row_of(*widths)
    assert "width=" not in code and code.count("grow=1)") == len(widths)


def test_a_width_that_differs_a_lot_stays() -> None:
    code = _row_of(80, 220)
    assert "width=80" in code or "width=220" in code


# Windows


def test_a_screen_that_a_window_shows_keeps_its_places() -> None:
    # The window shows only the upper left part of the screen. Rows would move objects out of it.
    window = ShowPopupWindow("Window", Rect(200, 100, 260, 220), screen=2, tag="Bit")
    places = {"Start": (10, 60, 110, 60), "Stop": (130, 60, 110, 60), "Close": (10, 140, 230, 60)}
    buttons = [press(text, rect, tag="Bit") for text, rect in places.items()]
    first = screen_of(1, (heading("MAIN"), press("Fan", (10, 100, 120, 60), tag="Bit"), window))
    second = screen_of(2, (heading("FAN 1", rect=Rect(20, 4, 200, 30)), *buttons))
    project = ea9_project(first, second, tags={"Bit": Tag("Bit", TagDataType.DISCRETE)})
    script = made_script(project)
    assert "Another screen shows this one in a window." in comments(script.text)
    assert 'screen(2, "Page 2", title_bar=False)' in script.text
    made = screens_of(script, project)[1].objects
    found = {o.off.text: o.rect for o in made if isinstance(o, PushButton)}
    assert found == {text: Rect(*rect) for text, rect in places.items()}


# Files


@pytest.mark.parametrize("micro", [True, False])
def test_the_tidy_and_the_exact_script_write_different_files(micro: bool) -> None:
    ending = "mgp" if micro else "eap9"
    page = screen_of(1, BODY)
    project = project_of(page)
    if not micro:
        project = replace(ea9_project(page), path=Path("old.eap9"))
    texts = [made_script(project, exact=exact).text for exact in (False, True)]
    folders = [re.findall(r'hmi\.save_preview\(HERE / "([^"]+)"\)', text) for text in texts]
    files = [re.findall(rf'"(old (?:tidy|new)\.{ending})"', text) for text in texts]
    assert folders == [["preview tidy"], ["preview"]]
    assert files == [["old tidy." + ending], ["old new." + ending]]


def test_a_number_keeps_its_digits_in_the_script() -> None:
    number = NumericDisplay("Speed", Rect(10, 100, 100, 60), tag="W", total_digits=3)
    code = tidy((number,))
    # pycmore does not know the numbers of the PLC, so it does not promise any.
    assert "digits=3" in code and "limits=" not in code


def test_the_script_looks_for_no_advice(monkeypatch: pytest.MonkeyPatch) -> None:
    project = old_micro_project.project()

    def never(*_: object) -> None:
        raise AssertionError("The script asked for an advice.")

    monkeypatch.setattr(_blocks, "advise_grow", never)
    monkeypatch.setattr(_advice, "advise_smaller", never)
    made_script(project)
