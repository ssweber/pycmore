"""What `pycmore.ea9._guesses` guesses for an old screen, and that its script loses nothing because of a guess."""

from __future__ import annotations

import contextlib
import os
import re
import runpy
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Generator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._guesses import heading_of, links, start_or_stop
from pycmore.ea9._object import Caption, Label, StyledObject, Unread, Visibility, with_fields
from pycmore.ea9._records import Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Condition, Frame
from pycmore.ea9._script import _Writer, made_script
from pycmore.ea9.kinds.buttons import ButtonAction, IndicatorButton
from pycmore.ea9.kinds.shapes import Rectangle
from pycmore.ea9.micro import ScreenProject, read_micro
from pycmore.ea9.objects import ChangeScreen, IndicatorLight, NumericDisplay, StaticText
from pycmore.screens import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    Font,
    LayoutWarning,
    Panel,
    Screen,
    write_micro,
)

from .test_ea9_objects import FIELDS
from .test_ea9_script import screen_of, screens_of
from .test_ea9_tidy_script import go, heading, press

ON, OFF = ButtonAction.SET_ON, ButtonAction.SET_OFF
RED, GREEN = 16, 32

# The words on a button


@pytest.mark.parametrize(
    ("text", "tag", "options", "role"),
    [
        # The whole text says it.
        ("Start", "Q", {}, "start"),
        ("ON", "Q", {}, "start"),
        ("Run", "Q", {"action": ON}, "start"),
        ("STOP", "Q", {}, "stop"),
        ("Halt", "Q", {}, "stop"),
        ("Off", "Q", {"action": OFF}, "stop"),
        ("Stop", "Q", {"action": ButtonAction.MOMENTARY_OFF}, "stop"),
        ("Ein", "Q", {}, "start"),
        ("AUS", "Q", {}, "stop"),
        ("Marche", "Q", {}, "start"),
        ("Arrêt", "Q", {}, "stop"),
        ("Marcha", "Q", {}, "start"),
        ("Paro", "Q", {}, "stop"),
        # The text and the tag say it.
        ("Fan ON", "FAN_START", {}, "start"),
        ("Start\nfan", "FAN_START", {}, "start"),
        ("Start pump 2", "PUMP2_START", {}, "start"),
        ("Fan 2\nstart", "FAN2_START", {}, "start"),
        ("Horn off", "HORN_STOP", {}, "stop"),
        ("Pumpe aus", "PUMPE_STOP", {}, "stop"),
        # The text alone is not enough, or it says something else.
        ("Horn off", "HORN_OFF", {}, None),
        ("On hold", "HOLD", {}, None),
        ("On hold", "HOLD_START", {}, None),
        ("Non-stop", "MODE", {}, None),
        ("Non-stop", "MODE_STOP", {}, None),
        ("Dry run", "DRY_RUN", {}, None),
        ("Start fan", "FAN", {}, None),
        ("Stop reset", "Q_STOP", {}, None),
        ("Start delay", "DELAY_START", {}, None),
        ("Delay start", "DELAY_START", {}, None),
        ("Stop time", "TIME_STOP", {}, None),
        ("Start Stop", "FAN_START", {}, None),
        ("Reset stop", "Q_STOP", {}, None),
        ("Start", "PUMPSTOP", {}, None),
        ("Restart", "LINE_RESTART", {}, None),
        ("ON/OFF", "Q", {}, None),
        ("Marche/Arrêt", "Q", {}, None),
        ("Start Stop", "Q_START", {}, None),
        ("Fan", "FAN_START", {}, None),
        ("", "FAN_START", {}, None),
        ("Go", "Q", {}, None),
        # The tag, the action, the other text or the color says something else.
        ("Start", "FAN_STOP", {}, None),
        ("OFF", "FAN_START", {}, None),
        ("ON", "Q_START", {"action": OFF}, None),
        ("Start", "Q", {"action": ButtonAction.MOMENTARY_OFF}, None),
        ("ON", "Q", {"action": ButtonAction.TOGGLE}, None),
        ("Stop", "Q", {"action": ButtonAction.TOGGLE}, None),
        ("ON", "Q", {"pressed": "OFF"}, None),
        ("Start", "FAN_START", {"color": RED}, None),
        ("Stop", "Q", {"color": GREEN}, None),
        ("Stop", "Q", {"color": RED}, "stop"),
    ],
)
def test_the_role_of_a_button(
    text: str, tag: str, options: dict[str, Any], role: str | None
) -> None:
    face = Caption(text=text, font=Font("Arial", 9), back_color=options.pop("color", None))
    pressed = replace(face, text=options.pop("pressed", text))
    button = replace(press("?", (10, 100, 100, 60), tag=tag, **options), off=face, on=pressed)
    writer = _writer((button,))
    assert start_or_stop(writer.meanings[id(button)]) == role


@pytest.mark.parametrize("text", ["ON", "Start", "OFF", "Halt", "Aus", "Fan stop"])
@pytest.mark.parametrize("lit", [None, "back_color", "text_color"])
def test_a_button_whose_lamp_shows_a_color_gets_no_role(text: str, lit: str | None) -> None:
    off = Caption(text=text, font=Font("Arial", 9), back_color=12, text_color=0)
    on = replace(off, **{lit: GREEN}) if lit else off
    tag = {"Fan stop": "FAN_STOP"}.get(text, "Q")
    button = IndicatorButton(
        "?",
        Rect(10, 100, 100, 60),
        tag=tag,
        lamp="C",
        on=on,
        off=off,
        action=ButtonAction.MOMENTARY_ON,
    )
    role = "start" if text in ("ON", "Start") else "stop"
    assert start_or_stop(_writer((button,)).meanings[id(button)]) == (None if lit else role)


# The title, and the buttons beside it


def small(text: str, *rect: int, **options: Any) -> StaticText:
    return heading(text, 9, rect=Rect(*rect), **options)


def number(*rect: int, label: str = "") -> NumericDisplay:
    shown = Label(shown=bool(label), text=label or None, font=Font("Arial", 9))
    return NumericDisplay("Number", Rect(*rect), tag="W", label=shown)


def lamp(on: str, off: str, *rect: int) -> IndicatorLight:
    faces = [Caption(text=text, font=Font("Arial", 9)) for text in (on, off)]
    return IndicatorLight("Lamp", Rect(*rect), tag="C", on=faces[0], off=faces[1])


def box(*rect: int) -> Rectangle:
    return Rectangle("Box", Rect(*rect), fill=False)


def cover(*rect: int) -> StyledObject:
    """Return a button that shows only while C is on, and that then hides what lies below it."""
    shows = Visibility(True, "C", Condition.EQUAL, 1.0)
    return press("Save first", (rect[0], rect[1], rect[2], rect[3]), tag="Q", visibility=shows)


def link(text: str, x: int = 350, y: int = 200, to: int = 2, **options: Any) -> ChangeScreen:
    return go(text, to, (x, y, 90, 50), **options)


# The text TITLE stands for the name of the case, because each screen needs a title of its own.
TITLE = heading("TITLE")
CORNER = heading("TITLE", rect=Rect(8, 4, 100, 20))
BODY = (press("Go", (10, 100, 100, 60)), press("Slow", (130, 100, 100, 60), tag="B"))
LOW = press("Go", (8, 200, 100, 60))
ITSELF = 999
HIDDEN = replace(TITLE.visibility, enabled=True, tag="C", value=1.0)
GERMAN = ("Back", "Zurück", *["Back"] * 7)

# The objects of a screen. Then come the arguments that the screen gets, without the title, and the texts of the
# buttons in the block title_bar(). None stands for a screen without a title bar.
SCREENS: dict[str, tuple[tuple[StyledObject, ...], tuple[str, ...] | None]] = {
    "Plain": ((TITLE, *BODY), ()),
    "Over a named value": (
        (TITLE, small("Speed", 8, 60, 80, 24), number(96, 46, 90, 55), LOW),
        (),
    ),
    "Over a label above": (
        (TITLE, small("Speed", 100, 44, 80, 20), number(100, 68, 90, 55), LOW),
        (),
    ),
    "Over a labeled value": ((TITLE, number(8, 50, 100, 70, label="Speed"), LOW), ()),
    "Over a line": ((TITLE, box(8, 34, 460, 2), *BODY), ()),
    "Over a frame": ((TITLE, box(4, 90, 300, 80), *BODY), ()),
    # The text can be the name of an object.
    "Value below": ((CORNER, number(8, 36, 100, 55), LOW), None),
    "Value beside": (
        (heading("TITLE", rect=Rect(8, 4, 60, 24)), number(80, 34, 90, 55), LOW),
        None,
    ),
    "Value in one row": (
        (heading("TITLE", rect=Rect(8, 20, 60, 24)), number(80, 4, 90, 55), LOW),
        None,
    ),
    "Value below wide": (
        (heading("TITLE", rect=Rect(8, 4, 150, 20)), number(8, 36, 90, 55), LOW),
        None,
    ),
    "Value further down": (
        (
            heading("TITLE", rect=Rect(200, 4, 100, 20)),
            press("Go", (8, 30, 100, 50)),
            number(200, 75, 90, 55),
        ),
        None,
    ),
    "Value and unit": (
        (CORNER, number(8, 36, 90, 55), small("rpm", 102, 52, 40, 20), LOW),
        None,
    ),
    "Line and value": ((CORNER, box(8, 27, 100, 2), number(8, 34, 100, 55), LOW), None),
    "Lamp below": ((CORNER, lamp("Runs", "Stopped", 8, 40, 100, 55), LOW), None),
    "Right above a lamp": (
        (heading("TITLE", rect=Rect(14, 4, 90, 24)), lamp("Runs", "Runs", 10, 32, 100, 55), LOW),
        None,
    ),
    "Two columns": (
        (
            CORNER,
            heading("PUMP 2", rect=Rect(200, 24, 100, 20)),
            press("Go", (8, 100, 100, 60)),
            press("Slow", (200, 100, 100, 60)),
        ),
        None,
    ),
    "Two in one row": ((CORNER, heading("PUMP 2", rect=Rect(200, 4, 100, 20)), *BODY), None),
    "Two sections": (
        (CORNER, *BODY, heading("PUMP 2", rect=Rect(8, 170, 100, 20)), LOW),
        None,
    ),
    "First of three": (
        (
            heading("TITLE", rect=Rect(8, 24, 100, 20)),
            press("Go", (8, 60, 120, 60)),
            press("Slow", (140, 60, 120, 60)),
            press("Fast", (270, 60, 120, 60)),
        ),
        None,
    ),
    # The text is no title for another reason.
    "3 of 60": ((TITLE, *BODY), None),
    "Page 1": ((TITLE, *BODY), None),
    "Seite 2": ((TITLE, *BODY), None),
    "12 March 2019": ((TITLE, *BODY), None),
    "Stand 24.12.2019": ((TITLE, *BODY), None),
    "Shift 12:30": ((TITLE, *BODY), None),
    "Close the door!": ((TITLE, *BODY), None),
    "Smaller than a note": (
        (small("TITLE", 100, 4, 200, 26), *BODY, heading("Note", rect=Rect(100, 200, 200, 26))),
        None,
    ),
    "With a colon:": ((TITLE, *BODY), None),
    "Blinks": ((replace(TITLE, content=replace(TITLE.content, text_blink=True)), *BODY), None),
    "Not always there": ((replace(TITLE, visibility=HIDDEN), *BODY), None),
    "Further down": ((heading("TITLE", rect=Rect(100, 180, 200, 26)), *BODY), None),
    "In a frame": ((box(4, 2, 472, 268), TITLE, *BODY), None),
    "Beside a lamp": ((TITLE, lamp("Runs", "Runs", 380, 4, 80, 40), *BODY), None),
    "Beside a button": ((TITLE, press("Go", (380, 4, 80, 50)), *BODY), None),
    # Back and Next
    "Back": ((TITLE, *BODY, link("Back")), ("back",)),
    "Back in capitals": ((TITLE, *BODY, link("BACK")), ("back",)),
    "Back beside": ((TITLE, link("Back", 380, 4), *BODY), ("back",)),
    "Arrow": ((TITLE, *BODY, link("<<")), ("back",)),
    "Arrow and Back": ((TITLE, *BODY, link("< Back")), ("back",)),
    "Next": ((TITLE, *BODY, link("Next")), ("next",)),
    "Next as arrow": ((TITLE, *BODY, link("->")), ("next",)),
    "Back and next": ((TITLE, *BODY, link("Back", 240), link("Next")), ("back", "next")),
    # Another word stays on the button.
    "German": (
        (TITLE, *BODY, link("Zurück", 240), link("Weiter")),
        ("title_bar", "Zurück", "Weiter"),
    ),
    "French": (
        (TITLE, *BODY, link("Retour", 240), link("Suivant")),
        ("title_bar", "Retour", "Suivant"),
    ),
    "Spanish": (
        (TITLE, *BODY, link("Volver", 240), link("Siguiente")),
        ("title_bar", "Volver", "Siguiente"),
    ),
    "Return": ((TITLE, *BODY, link("Return")), ("title_bar", "Return")),
    "Menu": ((TITLE, *BODY, link("Menu")), ("title_bar", "Menu")),
    "Main menu": ((TITLE, *BODY, link("MAIN MENU")), ("title_bar", "MAIN MENU")),
    "Menu and back": (
        (TITLE, *BODY, link("Menu", 240), link("Back")),
        ("back", "title_bar", "Menu"),
    ),
    "Alarms beside": ((TITLE, link("Alarms", 380, 4), *BODY), ("title_bar", "Alarms")),
    # A button that `back=` would change goes into the block too.
    "Back with a condition": (
        (TITLE, *BODY, link("Back", visibility=HIDDEN)),
        ("title_bar", "Back"),
    ),
    "Back that blinks": (
        (TITLE, *BODY, replace(link("Back"), content=Caption("Back", text_blink=True))),
        ("title_bar", "Back"),
    ),
    "Back in German too": (
        (TITLE, *BODY, replace(link("Back"), content=Caption(GERMAN))),
        ("title_bar", "Back"),
    ),
    "Back with a password": ((TITLE, *BODY, link("Back")), ("title_bar", "Back")),
    "Back and interlock": ((TITLE, *BODY, link("Back")), ("title_bar", "Back")),
    # These stay in the rows.
    "Menu of many": ((TITLE, link("Menu", 10), link("Alarms", 120), link("Pumps", 230)), ()),
    "Backwash": ((TITLE, *BODY, link("Backwash")), ()),
    "Back to somewhere": ((TITLE, *BODY, link("Back to Main")), ()),
    "Back and an arrow": ((TITLE, *BODY, link("Back >")), ()),
    "Back twice": ((TITLE, *BODY, link("Back", 240), link("Back", to=3)), ()),
    "Back to itself": ((TITLE, *BODY, link("Back", to=ITSELF)), ()),
    "Back in a frame": ((TITLE, *BODY, box(340, 190, 110, 70), link("Back")), ()),
    # A cover can lock a button, and it would stay behind.
    "Back under a cover": ((TITLE, *BODY, link("Back"), cover(350, 200, 90, 50)), ()),
    "Next under a cover": ((TITLE, *BODY, link("Next"), cover(350, 200, 90, 50)), ()),
    "Return under a cover": ((TITLE, *BODY, link("Return"), cover(360, 210, 50, 24)), ()),
    "Menu under a cover": ((TITLE, *BODY, link("Menu"), cover(415, 230, 50, 34)), ()),
    "Back with a mark": ((TITLE, *BODY, link("Back"), cover(420, 205, 12, 12)), ()),
    "Back on a box": ((TITLE, *BODY, box(400, 210, 70, 50), link("Back")), ()),
    "Two Backs in one place": (
        (TITLE, *BODY, link("Back"), link("Alarms", visibility=HIDDEN)),
        (),
    ),
    # The cover belongs to the title or to a button beside it, so the screen gets no title.
    "Title under a cover": ((TITLE, cover(120, 6, 80, 20), *BODY), None),
    "Cover beside the title": ((TITLE, link("Back", 380, 4), cover(385, 30, 60, 50), *BODY), None),
    "Two in one place beside": (
        (TITLE, link("Back", 380, 4), link("Alarms", 380, 4, visibility=HIDDEN), *BODY),
        None,
    ),
    # There is no title, so nothing goes into a bar.
    "No title": ((*BODY, link("Back")), None),
}
# Objects that overlap only in part keep their old places, so these screens get no title bar.
PLACED = {
    "Return under a cover",
    "Menu under a cover",
    "Back with a mark",
    "Back on a box",
    "Title under a cover",
    "Cover beside the title",
}
# No writer of pycmore writes these. So the tests add them after they read the file.
PROTECTED = {
    "Back with a password": Property(0x141B, True),
    "Back and interlock": Property(0x13ED, True),
}


def _screen(name: str, number: int) -> ea9_objects.Screen:
    """Return the screen of the case *name*. The target `ITSELF` stands for this screen."""

    def ready(n: int, obj: StyledObject) -> StyledObject:
        if isinstance(obj, StaticText) and obj.content.text == "TITLE":
            obj = replace(obj, content=replace(obj.content, text=name))
        if isinstance(obj, ChangeScreen) and obj.screen == ITSELF:
            obj = replace(obj, screen=number)
        return replace(obj, name=f"{type(obj).__name__}{n}")

    objects = tuple(ready(n, obj) for n, obj in enumerate(SCREENS[name][0], 1))
    return screen_of(number, objects, f"Case {number}")


def _protected(screen: ea9_objects.Screen, name: str) -> ea9_objects.Screen:
    """Return *screen* with the password or the interlock of the case *name*."""
    extra = PROTECTED.get(name)
    objects = (
        replace(obj, extra=(*obj.extra, extra)) if extra and isinstance(obj, ChangeScreen) else obj
        for obj in screen.objects
    )
    return replace(screen, objects=tuple(objects))


def _project(*screens: ea9_objects.Screen) -> ScreenProject:
    kinds = dict.fromkeys(("A", "B", "C", "Q"), TagDataType.DISCRETE)
    tags = {
        name: Tag(name, kind) for name, kind in (kinds | {"W": TagDataType.SIGNED_INT_16}).items()
    }
    return ScreenProject(PANEL_EA3_4IN, screens, tags, (), path=Path("old.mgp"))


def _writer(objects: tuple[StyledObject, ...]) -> _Writer:
    return _Writer(_project(screen_of(1, objects), screen_of(2)), (), Path("new.py"))


@pytest.mark.parametrize("name", SCREENS)
def test_the_title_and_the_buttons_of_the_title_bar(name: str) -> None:
    screen, others = _protected(_screen(name, 1), name), (screen_of(2), screen_of(3))
    writer = _Writer(_project(screen, *others), (), Path("new.py"))
    page = writer.pages[0]
    page.items = [writer.item(obj, page) for obj in screen.objects]
    found = heading_of(page.items, PANEL_EA3_4IN.height)
    result = None
    if found is not None:
        assert found.text == name
        options, in_bar = links(page.items, found)
        texts = [item.text for item in in_bar]
        result = (*options, *(["title_bar"] if texts else []), *texts)
    assert result == SCREENS[name][1]


def test_a_name_with_a_number_is_a_title() -> None:
    for text in ("PUMP 1", "MIXER 3", "MAIN 2", "LINE 2 WASHER"):
        writer = _writer((heading(text), *BODY))
        assert writer.pages[0].title == text


# What a guess leaves out

TRANSLATED = (*["Word"] * 2, "Wort", *["Word"] * 6)
UNREAD = Unread("content.text_blink", 7, "It is 7.", False)
# Each setting that a text or a button of the editor can have, with a value that is not its default.
LOSSES: list[tuple[str, Callable[[Any], Any]]] = [
    *(
        (path, lambda obj, path=path, value=value: with_fields(obj, {path: value}))
        for path, value, _ in dict.fromkeys((*FIELDS["StaticText"], *FIELDS["ChangeScreen"]))
        if path not in ("screen", "content.text") and not path.startswith("visibility.")
    ),
    ("visible", lambda obj: replace(obj, visibility=HIDDEN)),
    ("content.text", lambda obj: with_fields(obj, {"content.text": TRANSLATED})),
    ("PASSWORD", lambda obj: replace(obj, extra=(Property(0x141B, True),))),
    ("INTERLOCK", lambda obj: replace(obj, extra=(Property(0x13ED, True),))),
    ("0x1ffe", lambda obj: replace(obj, extra=(Property(0x1FFE, True),))),
    ("content.text_blink", lambda obj: replace(obj, unread=(UNREAD,))),
    ("NEW", lambda obj: replace(obj, unread=(Unread("NEW", 7, "It is 7.", None),))),
]


@pytest.mark.parametrize(("path", "change"), LOSSES, ids=[path for path, _ in LOSSES])
@pytest.mark.parametrize("moved", ["title", "Back", "Next", "Return", "Alarms"])
@pytest.mark.parametrize("micro", [True, False])
def test_the_script_says_what_a_guess_leaves_out(
    path: str, change: Callable[[Any], Any], moved: str, micro: bool
) -> None:
    """Compare two scripts for an object. In the second one, two screens have the title, so nothing moves."""
    old = (
        heading("LINE 3")
        if moved == "title"
        else link(moved, *(380, 4) if moved == "Alarms" else ())
    )
    if (types := [name for name in FIELDS if any(path == row[0] for row in FIELDS[name])]) and (
        type(old).__name__ not in types
    ):
        return
    objects = [change(old), *BODY, *([] if moved == "title" else [heading("LINE 3")])]
    texts = []
    for other in ("DRYER", "LINE 3"):
        project = _project(screen_of(1, tuple(objects)), screen_of(2, (heading(other), *BODY)))
        if not micro:
            pages = tuple(replace(each, panel=PANEL_4IN) for each in project.screens)
            project = replace(project, panel=PANEL_4IN, screens=pages, path=Path("old.eap9"))
        script = made_script(project).text
        first = script.partition("with Screen(")[2].partition("with Screen(")[0]
        texts.append(" ".join(re.sub(r"\n\s*#", "", first).split()))
    guessed, plain = texts
    assert "title_bar=False" in plain
    signs = (f"{path} was", f"About {path}:", f'"{path}"', f"{path}=")
    for sign in signs[:2]:
        assert sign not in plain or sign in guessed, plain
    if any(sign in plain for sign in signs):
        assert any(sign in guessed for sign in signs), plain


def test_the_script_says_what_differs_at_a_button_in_the_title_bar() -> None:
    button = with_fields(link("Alarms", 380, 4), {"content.text": TRANSLATED})
    code = made_script(_project(screen_of(1, (TITLE, button, *BODY)), screen_of(2, BODY))).text
    assert re.search(r"title_bar\(\):\n +# Different in the old project: content.text was", code)


def _ea9(*pages: tuple[StyledObject, ...]) -> ScreenProject:
    screens = (
        replace(screen_of(number, objects), panel=PANEL_7IN)
        for number, objects in enumerate(pages, 1)
    )
    return replace(_project(*screens), panel=PANEL_7IN, path=Path("old.eap9"))


@pytest.mark.parametrize("change", ["name", "interlock"])
def test_a_page_area_below_a_title_has_a_comment_of_its_own(change: str) -> None:
    whole = Rect(0, 0, PANEL_7IN.width, PANEL_7IN.height)
    area = StaticText("Background", whole, content=Caption(" ", back_color=9), frame=Frame.NONE)
    if change == "interlock":
        area = replace(area, name="ST_Page", extra=(Property(0x13ED, True),))
    script = made_script(_ea9((area, TITLE, *BODY), BODY)).text
    assert 'with Screen(1, "TITLE"):' in script
    said = " ".join(re.sub(r"\n\s*#", "", script).split())
    if change == "name":
        assert 'Different in the old project: name was "Background".' in said
        assert not re.search(r'This is about [\w ]+\. [\w ]+: name was "Background"', said)
    else:
        assert '- screen 1 "TITLE", the page: INTERLOCK was True' in said


@pytest.mark.parametrize("which", [0, 1])
def test_a_text_without_a_font_gives_no_title(which: int) -> None:
    texts = [TITLE, small("Note", 8, 200, 100, 24)]
    texts[which] = with_fields(texts[which], {"content.font": None})
    assert "title_bar=False" in made_script(_ea9((*texts, *BODY), BODY)).text


def test_an_exact_script_lists_the_password_of_back_in_the_title_bar_of_pycmore() -> None:
    with Panel(PANEL_EA3_4IN) as hmi:
        with Screen(1, "Main"):
            pass
        with Screen(2, "Second", back=1):
            pass
    first, second = hmi.screens
    objects = [
        replace(each, extra=(Property(0x141B, True),)) if isinstance(each, ChangeScreen) else each
        for each in second.objects
        if isinstance(each, StyledObject)
    ]
    project = _project(first, replace(second, objects=tuple(objects)))
    for exact in (True, False):
        top, _, code = made_script(project, exact=exact).text.partition("\nfrom ")
        assert '- screen 102 "Second", the button Back: PASSWORD was True' in top
        said = " ".join(re.sub(r"\n\s*#", "", code).split())
        assert (
            "This is about the button Back. Different in the old project: PASSWORD was True" in said
        )


def test_the_top_counts_two_buttons_with_the_same_text() -> None:
    locked = (Property(0x141B, True),)
    buttons = (link("Alarms", 10, extra=locked), link("Alarms", 200, extra=locked))
    top = made_script(_project(screen_of(1, buttons), screen_of(2, BODY))).text.partition(
        "\nfrom "
    )[0]
    assert 'screen_button "Alarms": PASSWORD was True, 2 times' in " ".join(top.split())


def test_the_top_names_a_button_that_no_longer_changes_its_color() -> None:
    off = Caption("Go", font=Font("Arial", 9), back_color=12)
    old = replace(press("Go", (10, 100, 100, 60)), off=off, on=replace(off, back_color=9))
    top = made_script(_project(screen_of(1, (old,)))).text.partition("\nfrom ")[0]
    assert '- button "Go": another color when on' in top


def test_a_box_that_hides_a_part_of_a_button_still_does() -> None:
    """The box is around the lamp, and lies on the left part of the button above it."""
    objects = (
        press("Go", (10, 60, 200, 60)),
        replace(box(4, 90, 70, 100), fill=True),
        lamp("Runs", "Runs", 10, 125, 60, 60),
    )
    text = made_script(_project(screen_of(1, objects))).text
    assert "Rows and columns do not work" in text and text.count("at=(") == 3


# Where Back stands


@pytest.mark.parametrize(
    "pages",
    [
        ("Back", "Back"),
        ("Back", "Back Next"),
        ("Next", "Back"),
        ("Back", "Back", "Next"),
        # These stay buttons with a text of their own, and leave the place of Back alone.
        ("Back", "Weiter"),
        ("Back", "Locked next"),
        ("Back Menu", "Next"),
        # The second page gets no title bar, so its button Next stays in a row.
        ("Back", "No title Next"),
    ],
    ids=" - ".join,
)
def test_each_trial_puts_back_where_the_script_does(
    pages: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    tried: list[tuple[_Writer, int, Rect]] = []
    run = _Writer.run

    def noted(self: _Writer, *args: Any, **options: Any) -> Any:
        made, problems = run(self, *args, **options)
        given = {page.number for page, _ in args}
        tried.extend(
            (self, number, obj.rect)
            for number in given & made.keys()
            for obj in made[number].objects
            if isinstance(obj, ChangeScreen) and obj.name == "SB_Back"
        )
        return made, problems

    monkeypatch.setattr(_Writer, "run", noted)
    screens = []
    for number, words in enumerate(pages, 1):
        to = number % len(pages) + 1
        objects = [*BODY] if "No title" in words else [heading(f"LINE {number}"), *BODY]
        if "Back" in words:
            objects.append(link("Back", 10, to=to))
        if "Menu" in words:
            objects.append(link("Menu", 120, to=to))
        if "ext" in words or "Weiter" in words:
            locked: dict[str, Any] = (
                {"extra": (Property(0x141B, True),)} if "Locked" in words else {}
            )
            objects.append(link("Weiter" if "Weiter" in words else "Next", 350, to=to, **locked))
        screens.append(screen_of(number, tuple(objects)))
    project = _project(*screens)
    script = made_script(project)
    has_next = "next=" in script.text
    assert has_next == any("Next" in words and "No title" not in words for words in pages)
    made = {
        screen.number: obj.rect
        for screen in screens_of(script, project)
        for obj in screen.objects
        if isinstance(obj, ChangeScreen) and obj.name == "SB_Back"
    }
    last = tried[-1][0]
    assert len(made) == sum("Back" in words for words in pages)
    for writer, number, rect in tried:
        assert writer is not last or rect == made[number]


# The old project, the script and the new project


@contextlib.contextmanager
def _in_folder(folder: Path) -> Generator[None]:
    before = os.getcwd()
    os.chdir(folder)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", LayoutWarning)
            yield
    finally:
        os.chdir(before)


def _texts(screen: ea9_objects.Screen) -> Counter[str]:
    """Return the texts that the operator reads. An arrow counts as Back or Next, and the title once."""
    arrows = {"<<": "back", "< back": "back", "->": "next"}
    found: Counter[str] = Counter()
    for obj in screen.objects:
        assert isinstance(obj, StyledObject)
        texts = {text.strip().casefold() for text in obj.seen_texts().values() if text}
        found.update(arrows.get(text, text) for text in texts - {""})
    return found


def _uses(screen: ea9_objects.Screen) -> Counter[tuple[Any, ...]]:
    """Return what each object of *screen* does: its tags, its action, its condition and the screen that it opens."""
    return Counter(
        (
            type(obj),
            tuple(name for _, name, _ in obj.used_tags()),
            getattr(obj, "action", None),
            obj.visibility.enabled,
            (getattr(obj, "screen", None) or 0) % 100,
        )
        for obj in screen.objects
        if isinstance(obj, StyledObject) and not obj.name.startswith("ST_TitleBar")
    )


@pytest.mark.skipif(sys.platform != "win32", reason="write_micro needs Jet for tags")
@pytest.mark.parametrize("first", [0, 1])
def test_a_guess_loses_nothing(first: int, tmp_path: Path) -> None:
    # The text of a C-more Micro does not blink. Each project has half of the other cases.
    names = [name for name in SCREENS if name != "Blinks"][first::2]
    pages = [_screen(name, number) for number, name in enumerate(names, 1)]
    with _in_folder(tmp_path):
        write_micro("old.mgp", pages, _project().tags)
        read = read_micro("old.mgp")
        old = replace(read, screens=tuple(map(_protected, read.screens, names)))
        script = made_script(old)
        Path("new.py").write_text(script.text, encoding="utf-8")
        runpy.run_path("new.py")
        new = read_micro("old tidy.mgp")
    assert (script.missing, script.problems) == (0, ())
    top, _, body = script.text.partition("\nfrom ")
    blocks = re.split(r"\n    with Screen\(", body.partition("\nhmi.")[0])[1:]
    for name, before, after, block in zip(names, old.screens, new.screens, blocks, strict=True):
        guess = SCREENS[name][1]
        assert _uses(before) == _uses(after), name
        assert _texts(before) == _texts(after), name
        head = block.partition("\n")[0]
        placed = "Rows and columns do not work" in " ".join(block.split())
        assert placed == (name in PLACED), name
        assert ("title_bar=False" in head) == (guess is None or placed), name
        assert (after.title == name) == (guess is not None), name
        for argument in ("back", "next"):
            assert (f"{argument}=" in head) == (argument in (guess or ())), name
        assert ("with title_bar():" in block) == ("title_bar" in (guess or ())), name
        # A number that is not in the new project is in the list at the top.
        lost = re.findall(
            rf'- screen {after.number} "[^"]*", ([^:]*):\s+(\w+) was True', " ".join(top.split())
        )
        assert lost == (
            [('screen_button "Back"', "PASSWORD" if "password" in name else "INTERLOCK")]
            if name in PROTECTED
            else []
        ), name
