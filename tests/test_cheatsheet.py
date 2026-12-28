"""Check each sentence, table and call of the cheat sheet, `src/pycmore/cmore-cheatsheet.md`.

A test names the sentences that it checks with `checks`, by a part of the sentence. `RECORDED` names
the evidence for the other facts: a test in another file, often one that runs C-more, or a sentence of
the notes in `docs/research/`. `ADVICE` has the sentences that state no fact about pycmore or C-more.
`test_each_sentence_has_a_check` fails for a sentence that is in none of the three, and for a part that is
not in the sheet. So if you change a sentence, look at its check too.

`test_docs.py` runs the examples.
"""

from __future__ import annotations

import ast
import inspect
import re
import sys
import typing
import warnings
from collections.abc import Callable
from dataclasses import fields
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

import pycmore
from pycmore import _agents, screens
from pycmore.cli import _parser
from pycmore.ea9 import _micro, _micro_alarms, _micro_messages
from pycmore.ea9._fonts import EA9_FONTS, MICRO_FONTS
from pycmore.ea9._images import PictureFile, png_of
from pycmore.ea9._object import StyledObject
from pycmore.ea9._schema import LAST_SCREEN, ActionName, FrameName
from pycmore.ea9.kinds import FUNCTIONS, trends
from pycmore.ea9.micro import _micro_problems
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import BUTTONS, STATES
from pycmore.screens import PLANT_LIGHT, LayoutError, PanelSize, Theme
from pycmore.tags import MAX_STRING_CHARS, MAX_TAG_NAME, Device, DeviceKind, Tag, TagDataType

ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / "src" / "pycmore" / _agents.CHEATSHEET_FILE
TEXT = SHEET.read_text(encoding="utf-8")
CODE = re.findall(r"^```python\n(.*?)^```$", TEXT, re.MULTILINE | re.DOTALL)
PROSE = re.sub(r"^```.*?^```$", "", TEXT, flags=re.MULTILINE | re.DOTALL)
MAX_WORDS = 2000

NAMES = vars(screens)
SIZES: dict[str, PanelSize] = {n: v for n, v in NAMES.items() if isinstance(v, PanelSize)}
CM5, EA9, MICRO = screens.PANEL_7IN, screens.PANEL_EA9_7IN, screens.PANEL_EA3_4IN

# The names of pycmore.screens that the sheet leaves out. Each is for an old project, for the
# translations or for a type annotation, or a message is about it.
LEFT_OUT = set(
    "ActionName FrameName LanguageProblem MicroMessage Panel PanelSize ScreenProject Theme "
    "check_languages read_ea9 read_micro write_script".split()
)

# The evidence for a fact that no test here can show. Most of these are about what C-more does.
MICRO_NOTES = "docs/research/micro-screens.md"
IMPORT_NOTES = "docs/research/screen-import-tags.md"
RECORDED = {
    "The file then has the PLCs of your project": (
        "tests/test_ea9_devices.py",
        "def test_the_plcs_of_a_project_keep_their_numbers",
    ),
    "It makes `pump.cmpv`": (
        "tests/test_cli_convert.py",
        "def test_it_writes_the_result_next_to_the_source",
    ),
    "`add-screens` and `push` bring the messages": (
        "tests/test_cli_add_screens_programs.py",
        "def test_a_message_that_the_project_lacks_goes_into_messages_json",
    ),
    "Its `limits=` and `zones=` are what the operator reads": (
        "tests/test_simulator_live.py",
        "def test_the_zones_of_a_gauge_with_decimals_are_what_the_operator_sees",
    ),
    "an import does not scale the screens": (IMPORT_NOTES, "did not scale the objects"),
    "The import adds every one to your project": (
        "tests/test_ea9_import_live.py",
        "def test_an_import_into_an_ea9_project",
    ),
    "for a window that is open while the bit is on": (
        "tests/test_simulator_live.py",
        "def test_a_screen_button_in_a_window_changes_the_panel",
    ),
    "the bit is on only during the press": (
        "tests/test_simulator_live.py",
        "def test_the_action_of_a_button_changes_its_tag",
    ),
    "`press_delay=2` asks for a press of 2 seconds": (
        "tests/test_simulator_live.py",
        "def test_a_press_that_is_shorter_than_press_delay_does_nothing",
    ),
    "They add the tags that your project lacks": (
        "tests/test_cli_add_screens_live.py",
        "def test_an_import_does_what_add_screens_said",
    ),
    "the `.mgp` file is the whole project": (
        "tests/test_micro_project_live.py",
        "def test_ea1_pgm_keeps_every_setting_and_tag",
    ),
    "The new screen gets another number": (
        IMPORT_NOTES,
        "Both programs gave the screens 1 and 2 of the file the free numbers 3 and 4.",
    ),
    "your buttons then open the old screen": (
        IMPORT_NOTES,
        "A button to screen 2 still went to screen 2, the old one.",
    ),
    "An import only adds screens": (
        "tests/test_ea9_import_live.py",
        "def test_an_import_into_a_c_more_9_03_project_changes_the_buttons",
    ),
    "Never tick it in C-more Micro": (
        MICRO_NOTES,
        "the messages 1, 2 and 3 of the import became 10, 11 and 12",
    ),
    "your message gets another one without a warning": (MICRO_NOTES, "EA1-PGM gave no warning."),
    "An import leaves them behind": (
        "tests/test_micro_project_live.py",
        "def test_an_import_leaves_the_alarms_behind",
    ),
    "An import into C-more 9.03 keeps an old table with the same name": (
        "docs/research/ea9-architecture.md",
        "sheet with that name, C-more keeps it, shows no message",
    ),
    "While a `popup` is open, no button below it works": (
        "tests/test_simulator_live.py",
        "def test_a_modal_window_blocks_the_screen_and_takes_the_keypad",
    ),
    "`text_display` is then empty": (
        "tests/test_simulator_live.py",
        "def test_a_text_display_shows_the_text_of_a_bit_and_of_a_number",
    ),
    "is empty if it is too low": (
        "tests/test_simulator_micro_labels_live.py",
        "def test_a_lookup_shows_only_the_lines_that_have_room",
    ),
    "shows MOVING if both switches are off, and also if both are on": (
        "tests/test_simulator_live.py",
        "def test_a_valve_shows_each_state_of_its_two_switches",
    ),
    "can take more room on a C-more Micro than its lines need": (
        "tests/test_simulator_micro_labels_live.py",
        "def test_a_label_of_several_lines_takes_the_height_that_pycmore_calculates",
    ),
    "is empty each time that its screen opens": (
        "tests/test_simulator_micro_trends_live.py",
        "def test_the_graph_of_a_micro_starts_again_when_its_screen_opens",
    ),
}
ADVICE = [
    "The screens of a CM5, an EA9 panel or a C-more Micro",
    "[examples to copy]",
    "The short examples below leave it out",
    "Without a project, leave it out",
    "Pass only the tags that the screens need",
    'For "and" and "or", let the PLC calculate a bit',
    "Many PLCs store 50.5 as 505",
    "Save the project",
    "choose File > Import > Project Data",
    "Tick Screen Data and Tag Name Database, and nothing else",
    "Select all screens and press OK",
    "first make a project for your panel type",
    "Use free numbers",
    "Type them under Setup > Alarm Control Setup",
    "Set them in C-more after each import",
    "If a button and the PLC program both write `Y1`",
    "Let the button write a bit such as `C1`",
    "Give each number that the PLC can write a text",
    "is no emergency stop",
    "Test each screen on the panel",
]
CHECKED: list[str] = []


def checks(*parts: str) -> Callable[[Any], Any]:
    """Say that the test below checks each sentence of the sheet that has one of *parts*."""
    CHECKED.extend(parts)
    return lambda test: test


def sentences() -> list[str]:
    """Return each sentence of the sheet that is not in a table, a heading or an example."""
    found = []
    for line in PROSE.splitlines():
        if line and not line.startswith(("#", "|")):
            line = re.sub(r"^- \*\*[^*]+\.\*\* ", "", line)  # The topic of the point.
            line = re.sub(r"^(- |\d\. )", "", line)
            found += re.split(r"(?<=\.)(?:\*\*)? +(?=[A-Z*`])", line)
    return found


def table(header: str) -> list[list[str]]:
    """Return the rows of the table whose first line is *header*."""
    _, found, rest = TEXT.partition(f"{header}\n|---|")
    assert found, header
    rows = rest.partition("\n\n")[0].splitlines()[1:]
    return [[cell.strip() for cell in re.split(r"(?<!\\)\|", row)[1:-1]] for row in rows]


def quoted(text: str) -> list[str]:
    return re.findall(r"`([^`]+)`", text)


def sentence(part: str) -> str:
    (found,) = [each for each in sentences() if part in each]
    return found


def built(
    code: str | Callable[[], object], size: PanelSize = CM5, **options: Any
) -> tuple[Any, list[str]]:
    """Run *code* on a screen of *size*. Return the panel and the warnings."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with screens.panel(size, **options) as hmi:
            with screens.screen(1, "Test"):
                exec(code, dict(NAMES)) if isinstance(code, str) else code()
            for number, title in ((2, "Menu"), (3, "Pumps")):
                with screens.screen(number, title):
                    screens.text(title)
    return hmi, [str(each.message) for each in caught]


def last(code: str, size: PanelSize = CM5, **options: Any) -> Any:
    """Return the last object that *code* adds."""
    return built(code, size, **options)[0].screens[0].objects[-1]


def accepts(code: str, size: PanelSize, **options: Any) -> bool:
    """Return whether `panel` accepts *code*, and for a C-more Micro also `write_micro`."""
    try:
        hmi, _ = built(code, size, **options)
    except LayoutError:
        return False
    return not size.micro or not [*_micro_problems(hmi.screens, fitted=True)]


@pytest.fixture(autouse=True)
def pictures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Work in a folder with the pictures that the calls of the sheet name."""
    monkeypatch.chdir(tmp_path)
    for name in ("logo", "run", "stop", "pump"):
        blue = PictureFile(60, 40, bytes((0, 0, 200)) * 2400)
        Path(f"{name}.png").write_bytes(png_of(blue))


# ---------------------------------------------------------------- the whole sheet


def test_each_sentence_has_a_check() -> None:
    known = [*CHECKED, *RECORDED, *ADVICE]
    found = sentences()
    assert [each for each in found if not any(part in each for part in known)] == []
    assert [part for part in known if not any(part in each for each in found)] == []


@pytest.mark.parametrize("part", RECORDED)
def test_the_evidence_exists(part: str) -> None:
    file, words = RECORDED[part]
    text = (ROOT / file).read_text(encoding="utf-8")
    assert " ".join(words.split()) in " ".join(text.split())


def test_the_sheet_is_short() -> None:
    assert len([word for word in TEXT.split() if re.search(r"\w", word)]) <= MAX_WORDS


@checks("`Device`, `Tag` and `read_tags_csv` are in `pycmore`")
def test_the_sheet_names_every_public_name() -> None:
    used = set(re.findall(r"\w+", TEXT))
    assert set(screens.__all__) - used == LEFT_OUT
    code = "\n".join([*CODE, *(call for row in objects() for call in quoted(row[0]))])
    names = {node.id for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Name)}
    other = {name for name in names if name in pycmore.__all__ and name not in screens.__all__}
    assert other == {"Device", "Tag", "read_tags_csv"}


@checks("prints the help of `button`")
def test_the_help_exists() -> None:
    assert "pydoc pycmore.screens.button" in TEXT and inspect.getdoc(screens.button)


@checks(
    "`workspace=` is the folder of `pycmore pull plant`",
    "Run `pycmore add-screens pump.eap9 plant` and `pycmore push plant`",
    "run `pycmore convert-screens pump.eap9`",
)
def test_the_commands_exist() -> None:
    found = [each.split()[1:] for each in quoted(PROSE) if each.startswith("pycmore ")]
    assert len(found) == 4
    known = {_parser().parse_args(argv).command for argv in found}
    assert known == {"pull", "add-screens", "push", "convert-screens"}


@checks(
    "A `LayoutWarning` says what helps, and pycmore still writes the file",
    "A `LayoutError` ends",
    "They replace a file without asking",
)
@pytest.mark.parametrize("micro", [False, True], ids=["write_ea9", "write_micro"])
def test_a_writer_replaces_a_file_also_after_a_warning(micro: bool) -> None:
    writer = screens.write_micro if micro else screens.write_ea9
    size, file = (MICRO, Path("mine.mgp")) if micro else (CM5, Path("mine.eap9"))
    hmi, said = built("text('Temperature', width=20, height=20)", size)
    assert len(said) == 1
    file.write_bytes(b"mine")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        writer(file, hmi)
    assert file.stat().st_size > 1000
    with pytest.raises(LayoutError):
        built("lamp('A', tag='A', role='primary')", size)


@checks("`write_ea9` and `write_micro` need Windows")
def test_the_writers_need_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    tags = [Tag("A", "Discrete")]
    for writer, size, file in (
        (screens.write_ea9, CM5, "new.eap9"),
        (screens.write_micro, MICRO, "new.mgp"),
    ):
        hmi, _ = built("button('A', tag='A')", size, tags=tags)
        with pytest.raises(RuntimeError, match="only on Windows"):
            writer(file, hmi)


@checks("Always pass `tags=`, so that pycmore finds a wrong name")
def test_a_wrong_name() -> None:
    call = "button('A', tag='Strat')"
    assert accepts(call, CM5) and not accepts(call, CM5, tags=[Tag("Start", "Discrete")])


# ---------------------------------------------------------------- panels


@checks("For portrait, write `PANEL_4IN.portrait`")
def test_the_panels() -> None:
    writers = {
        "CM5: `write_ea9`": "",
        "EA9: `write_ea9`": "EA9_",
        "C-more Micro: `write_micro`": "EA3_",
    }
    rows = table("| Writer | Constants |")
    assert [row[0] for row in rows] == [*writers]
    found: dict[str, tuple[int, int]] = {}
    for first, cell in rows:
        for names, width, height in re.findall(r"((?:`\w+`(?:, | and )?)+) (\d+) x (\d+)", cell):
            for name in quoted(names):
                found[name] = (int(width), int(height))
                family = re.match(r"PANEL_(EA\d_)?", name)
                assert family and (family[1] or "") == writers[first]
                assert SIZES[name].micro == ("write_micro" in first)
    assert found == {name: (size.width, size.height) for name, size in SIZES.items()}
    portrait = screens.PANEL_4IN.portrait
    assert (portrait.width, portrait.height) == (272, 480)


@checks("a 7 inch panel has room for 4 rows of 4 buttons, and a 4 inch panel for 3 rows of 4")
@pytest.mark.parametrize(
    ("name", "rows"),
    [("PANEL_7IN", 4), ("PANEL_EA9_7IN", 4), ("PANEL_4IN", 3), ("PANEL_EA3_4IN", 3)],
)
def test_the_room_for_buttons(name: str, rows: int) -> None:
    def warned(rows: int, columns: int) -> list[str]:
        def fill() -> None:
            for row in range(rows):
                with screens.row():
                    for column in range(columns):
                        screens.button("Jog", tag=f"T{row}_{column}")

        return built(fill, SIZES[name])[1]

    assert warned(rows, 4) == []
    assert "needs" in warned(rows + 1, 4)[0] and "needs" in warned(rows, 5)[0]


@checks("at least 60 x 60 pixels, or 40 x 40 on a panel of 320 x 240")
def test_the_size_to_touch() -> None:
    assert {(size.touch, (size.width, size.height) == (320, 240)) for size in SIZES.values()} == {
        (60, False),
        (40, True),
    }


# ---------------------------------------------------------------- tags


@checks(
    "`Device` makes a",
    "For any other PLC, use `read_tags_csv`",
    "The second argument is the name of the PLC",
    "the name is `DEV001`",
)
def test_the_devices() -> None:
    kinds = re.findall(r'`"([^"]+)"`', sentence("`Device` makes a"))
    assert kinds == [*typing.get_args(DeviceKind)]
    parameters = [*inspect.signature(Device).parameters.values()]
    assert (parameters[1].name, parameters[1].default) == ("name", "DEV001")
    # "also for a BRX"
    with pytest.raises(ValueError, match="BRX"):
        Device("brx")  # ty: ignore[invalid-argument-type]


@checks("The types are")
def test_the_data_types() -> None:
    assert set(quoted(sentence("The types are"))) == {each.value for each in TagDataType}


# ---------------------------------------------------------------- places


@checks(
    "place their objects from top to bottom",
    "an object has the standard size for the panel",
    "`grow=1` fills the space that is left, and `grow=2` gets twice as much",
    "fills only the width",
)
def test_the_places() -> None:
    for block in ("column()", 'group("G")'):
        a, b = (
            built(f"with {block}:\n  button('A', tag='A')\n  button('B', tag='B')")[0]
            .screens[0]
            .objects[-2:]
        )
        assert a.rect.bottom <= b.rect.y and a.rect.x == b.rect.x
    hmi = built("button('A', tag='A', grow=1); button('B', tag='B', grow=2)")[0]
    a, b = hmi.screens[0].objects[-2:]
    assert a.rect.bottom <= b.rect.y
    assert abs(b.rect.height - 2 * a.rect.height) <= 2 and a.rect.height > 80
    plain = last("button('A', tag='A')").rect
    wide = last("button('A', tag='A', horizontal='stretch')").rect
    assert wide.width > plain.width and wide.height == plain.height
    high = last("with row(grow=1): button('A', tag='A', vertical='stretch')").rect
    assert high.height > plain.height and high.width == plain.width
    small = last("button('A', tag='A')", screens.PANEL_4IN).rect
    assert small.width < plain.width


@checks("`to=`, `back=` and `next=` accept the title or the number of a screen")
@pytest.mark.parametrize("size", [CM5, MICRO])
def test_a_screen_has_a_title_and_a_number(size: PanelSize) -> None:
    def screens_of(target: int | str) -> tuple[Any, ...]:
        with screens.panel(size) as hmi:
            with screens.screen(1, "Menu", back=target, next=target):
                screens.screen_button("Go", to=target)
            with screens.screen(7, "Pumps"):
                screens.text("Pumps")
        return hmi.screens

    assert screens_of(7) == screens_of("Pumps")


@checks(
    "is a block like `screen`",
    "A `screen_button` to its title turns the bit on",
    "A C-more Micro has no `popup`",
)
def test_a_popup() -> None:
    call = next(each for each in quoted(PROSE) if each.startswith("popup("))

    def windows(size: PanelSize, button: str) -> tuple[Any, ...]:
        with screens.panel(size) as hmi:
            with screens.screen(1, "Pumps"):
                exec(button, dict(NAMES))
            with eval(call, dict(NAMES)):
                screens.text("Speed")
        return hmi.screens

    by_title = windows(CM5, 'screen_button("Pump 1", to="Pump 1")')[0].objects
    by_bit = windows(CM5, 'button("Pump 1", tag="Show_Pump1", action="set_on")')[0].objects
    assert "Show_Pump1" in repr(by_title) and by_title[-1] == by_bit[-1]
    with pytest.raises(LayoutError, match="popup"):
        windows(MICRO, 'text("Pumps")')


# ---------------------------------------------------------------- the objects


def objects() -> list[list[str]]:
    return table("| Call | What it is for | C-more Micro |")


def calls(cell: str) -> list[str]:
    found = quoted(cell)
    assert ", ".join(f"`{call}`" for call in found) == cell
    return found


def function_of(call: str) -> str:
    return call.partition("(")[0]


@checks("Every call works on a CM5 and an EA9 panel")
@pytest.mark.parametrize("row", objects(), ids=lambda row: row[0])
def test_each_call_works_where_the_table_says(row: list[str]) -> None:
    cell, _, micro = row
    for call in calls(cell):
        for size in (CM5, EA9):
            assert built(call, size)[1] == []
        assert accepts(call, MICRO) == (micro == "yes"), call
        if micro == "yes":
            assert built(call, MICRO)[1] == []


@pytest.mark.parametrize(
    "row", [row for row in objects() if row[2] != "yes"], ids=lambda row: row[0]
)
def test_what_to_use_on_a_micro_works_there(row: list[str]) -> None:
    works = {function_of(call) for each in objects() if each[2] == "yes" for call in calls(each[0])}
    assert row[2] == "no" or row[2].startswith("no, ")
    for word in quoted(row[2]):
        if "(" in word:
            assert built(word, MICRO)[1] == []
        elif word == "MicroAlarm":
            assert "alarms" in inspect.signature(screens.write_micro).parameters
        else:
            assert word in works


@pytest.mark.skipif(sys.platform != "win32", reason="The writers need Windows")
@pytest.mark.parametrize("micro", [False, True], ids=["write_ea9", "write_micro"])
def test_the_writers_accept_every_call(micro: bool) -> None:
    rows = [row for row in objects() if not micro or row[2] == "yes"]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with screens.panel(MICRO if micro else CM5) as hmi:
            for number, call in enumerate((c for row in rows for c in calls(row[0])), start=10):
                with screens.screen(number, str(number)):
                    exec(call, dict(NAMES))
            for number, title in ((2, "Menu"), (3, "Pumps")):
                with screens.screen(number, title):
                    screens.text(title)
    types: dict[str, frozenset[TagDataType]] = {}
    for screen in hmi.screens:
        for obj in screen.objects:
            assert isinstance(obj, StyledObject)
            for _, name, use in obj.used_tags():
                types[name] = types.get(name, use.types) & use.types
    string = TagDataType.ASCII_STRING
    order = [TagDataType.SIGNED_INT_16, TagDataType.UNSIGNED_INT_16, TagDataType.DISCRETE, string]
    tags = []
    for name, accepted in types.items():
        kind = next(each for each in order if each in accepted)
        tags.append(Tag(name, kind, data_count=8 if kind is string else 1))
    if micro:
        screens.write_micro("all.mgp", hmi, tags)
        assert len(screens.read_micro("all.mgp").screens) == len(hmi.screens)
    else:
        screens.write_ea9("all.eap9", hmi, tags)
        assert len(screens.read_ea9("all.eap9").screens) == len(hmi.screens)


def test_the_table_has_every_function() -> None:
    assert {function_of(call) for row in objects() for call in calls(row[0])} == set(FUNCTIONS)


@checks('`""` is no label', "The first argument is the label above the object")
def test_the_first_argument() -> None:
    assert last('lamp("Pump", tag="Run")').label.text == "Pump"
    assert not last('lamp("", tag="Run")').label.shown
    assert last('button("Jog", tag="Jog")').on.text == "Jog"


@checks("Each also accepts", "A setting is [what has no argument]")
def test_every_object_accepts_the_common_arguments() -> None:
    *words, line = quoted(sentence("Each also accepts"))
    assert line == "line"
    values = {
        "width=": "300",
        "height=": "300",
        "grow=": "1",
        "at=": "(0, 0, 300, 300)",
        "visible=": "'Show'",
        "style=": "Style()",
        "name=": "'X1'",
        "settings=": "{}",
    }
    assert words == [*values]
    for row in objects():
        for call in calls(row[0]):
            for word, value in values.items():
                if call == "line()" and word in ("height=", "grow="):
                    assert not accepts(f"line({word}{value})", CM5)
                elif word not in call:
                    # Every call has an argument before this one, except `alarm_list()` and `line()`.
                    code = f"{call[:-1]}{'' if call.endswith('()') else ', '}{word}{value})"
                    assert accepts(code, CM5), code
    button = next(each for each in quoted(PROSE) if 'settings={"sound"' in each)
    assert last(button).sound is not None


# ---------------------------------------------------------------- roles and buttons


@checks(
    "The first five are for `lamp`, `text`, `box`, `circle`, `line`, `roles=` and `zones=`",
    "A `button` accepts all nine",
)
def test_the_roles() -> None:
    rows = [role for row in table("| Role | Meaning |") for role in quoted(row[0])]
    assert rows[:5] == [*STATES]
    assert sorted(rows) == sorted(BUTTONS) and len(rows) == 9
    for role in rows:
        assert accepts(f"button('A', tag='A', role='{role}')", CM5)
        for code in (
            f"lamp('A', tag='A', role='{role}')",
            f"text('A', role='{role}')",
            f"box(role='{role}')",
            f"circle(role='{role}')",
            f"line(role='{role}')",
            f"text_display('A', tag='A', states={{0: 'a'}}, roles={{0: '{role}'}})",
            f"gauge('A', tag='A', limits=(0, 9), zones={{'{role}': (1, 2)}})",
        ):
            assert accepts(code, CM5) == (role in STATES), code


@checks("A `lamp` has the color while its bit is on", "A `button` always has it, but with `lamp=`")
@pytest.mark.parametrize("size", [CM5, MICRO])
def test_when_a_role_shows(size: PanelSize) -> None:
    color = PLANT_LIGHT.colors("danger").back

    def shown(code: str) -> tuple[bool, bool]:
        obj = last(code, size)
        return obj.off.back_color == color, obj.on.back_color == color

    assert shown("lamp('A', tag='A', role='danger')") == (False, True)
    assert shown("button('A', tag='A', role='danger')") == (True, True)
    assert shown("button('A', tag='A', role='danger', lamp='B')") == (False, True)


@checks(
    "`action=` is",
    'The default is `"momentary_on"`',
    'With `"toggle"`, pass `on=` too',
    "writes one bit and shows another",
    "A C-more Micro does not have it",
)
def test_the_actions() -> None:
    names = re.findall(r'`"(\w+)"`', sentence("`action=` is"))
    assert sorted(names) == sorted(typing.get_args(ActionName))
    default = last("button('A', tag='A')")
    assert default == last("button('A', tag='A', action='momentary_on')")
    toggle = last("button('A', tag='A', action='toggle')")
    assert toggle.on == toggle.off
    hmi, said = built("button('A', tag='A', action='toggle')")
    assert "looks the same while 'A' is on and off" in said[0]
    pair = next(each for each in quoted(PROSE) if "lamp=" in each and each.startswith("button("))
    assert {"P1_Start", "P1_Run"} <= set(re.findall(r"\w+", repr(last(pair))))
    delayed = "button('A', tag='A', press_delay=2)"
    assert (accepts(delayed, CM5), accepts(delayed, MICRO)) == (True, False)


@checks(
    "`visible=` accepts a bit, or one comparison of a tag with a number",
    "`when` refuses",
    "a `text_display` with `states=` can compare only its own tag",
)
def test_visible() -> None:
    tags = [Tag("Bit", "Discrete"), Tag("Real", "Floating_PT_32"), Tag("Word", "Signed_int_16")]
    for size in (CM5, MICRO):
        assert accepts("text('A', visible='Bit')", size, tags=tags)
        assert accepts("text('A', visible=when('Word', '>', 1))", size, tags=tags)
        assert not accepts("text('A', visible=when('Real', '>', 1))", size, tags=tags)
        states = "text_display('A', tag='Word', states={{1: 'a'}}, visible=when('{}', '!=', 2))"
        assert accepts(states.format("Word"), size)
        assert accepts(states.format("Other"), size) == (size == CM5)


# ---------------------------------------------------------------- numbers


TANK = [Tag("Level", "Signed_int_16")]


def picture_of(code: str, value: object) -> str:
    hmi, _ = built(code, tags=TANK)
    (first, *_) = hmi.save_preview("preview", values={"Level": value})
    return first.read_text(encoding="utf-8")


@checks("With `decimals=1`, an object shows it as 50.5")
def test_decimals() -> None:
    assert "50.5<" in picture_of("numeric_display('A', tag='Level', decimals=1)", 505)
    entry = last("numeric_entry('A', tag='Level', decimals=1, limits=(0, 100))", tags=TANK)
    assert (entry.range.minimum, entry.range.maximum) == (0, 100)


@checks("use the number in the tag: 505", 'Or pass what the operator reads: `Decimal("50.5")`')
@pytest.mark.parametrize(
    "call",
    [
        "text('A', visible=when('Level', '>', {}))",
        "trend('A', tag='Level', limits=(0, {}))",
        "up_down('A', tag='Level', step={0}, limits=(0, {0}))",
        "recipe_button('A', values={{'Level': {}}})",
    ],
)
def test_the_number_in_the_tag(call: str) -> None:
    named = quoted(sentence("use the number in the tag: 505"))
    assert named == ["when", "trend", "up_down", "recipe_button", "save_preview(values=)"]
    shown = "numeric_display('N', tag='Level', decimals=1);"
    raw = last(shown + call.format(505), tags=TANK)
    code = "from decimal import Decimal\n" + shown + call.format('Decimal("50.5")')
    assert raw == last(code, tags=TANK)
    assert picture_of(shown, 505) == picture_of(shown, Decimal("50.5"))


# ---------------------------------------------------------------- looks


@checks("The themes are", "`font=` is for an object with a text, and for a block")
def test_the_themes_and_the_font_argument() -> None:
    themes = {name for name, value in NAMES.items() if isinstance(value, Theme)}
    assert set(quoted(sentence("The themes are"))) == themes
    for name in quoted(sentence("`font=` is for an object with a text"))[1:]:
        assert "font" in inspect.signature(NAMES[name]).parameters
    assert accepts("button('A', tag='A', font=Font('Arial', 20))", CM5)


@checks(
    "CM5 and EA9 panels have fonts such as", "A C-more Micro has Arial and the KOYO and DSEG fonts"
)
def test_the_fonts() -> None:
    names = re.findall(r"Arial|Tahoma|Verdana", sentence("CM5 and EA9 panels have fonts"))
    assert set(names) <= set(EA9_FONTS.text) and len(names) == 3
    assert {re.sub(r"\d.*", "", name) for name in MICRO_FONTS.text} == {"Arial", "KOYO", "DSEG"}


@checks("The frames `simple`, `raised` and `double` are for every panel")
def test_the_frames() -> None:
    frames = quoted(sentence("The frames `simple`"))
    assert set(frames) <= set(typing.get_args(FrameName))
    for frame in frames:
        for size in (CM5, EA9, MICRO):
            for call in ("button('A', tag='A', {})", "numeric_display('A', tag='A', {})"):
                assert built(call.format(f"style=Style(frame='{frame}')"), size)[1] == []


# ---------------------------------------------------------------- limits and files


def test_the_limits() -> None:
    rows = {row[0]: row[1:] for row in table("| | CM5, EA9 | C-more Micro |")}
    assert rows == {
        "Screen number": [f"1 to {LAST_SCREEN}"] * 2,
        "Screen title": ["can be empty", f"1 to {_micro.MAX_TITLE} characters"],
        "Objects on a screen": [
            "no limit in pycmore",
            f"{_micro.MAX_DYNAMIC}, and {_micro.MAX_STATIC} texts and shapes",
        ],
        "Tag name": [f"{MAX_TAG_NAME} characters", f"{_micro.MAX_TAG_NAME}, in capitals"],
        "Text in a tag": [f"{MAX_STRING_CHARS} characters", str(_micro.MAX_STRING)],
        "Lines of a `trend`": [str(trends._MOST_LINES), str(trends._MICRO_LINES)],
    }

    def titled(title: str, size: PanelSize) -> bool:
        try:
            with screens.panel(size), screens.screen(1, title):
                screens.text("A")
        except LayoutError:
            return False
        return True

    assert (titled("", CM5), titled("", MICRO)) == (True, False)
    assert (titled("x" * 32, MICRO), titled("x" * 33, MICRO)) == (True, False)
    many = "for n in range({}): button('', tag=f'T{{n}}', at=(n % 30 * 16, n // 30 * 16, 16, 16))"
    assert accepts(many.format(300), CM5)
    assert (accepts(many.format(64), MICRO), accepts(many.format(65), MICRO)) == (True, False)


@checks("A CM5 or an EA9 panel shows the messages and the alarms of your project", "writes none")
def test_messages_and_alarms_of_a_micro() -> None:
    (code,) = [each for each in CODE if "MicroAlarm" in each]
    assert f"# 1 to {_micro_messages.MAX_NUMBER}\n" in code
    assert f"# at most {_micro_alarms.MAX_ALARMS}\n" in code
    assert {"messages", "alarms"} <= inspect.signature(screens.write_micro).parameters.keys()
    assert not {"messages", "alarms"} & inspect.signature(screens.write_ea9).parameters.keys()


@checks(
    "`preview/index.html` has all screens and warnings",
    "A red dashed outline marks a text that does not fit",
)
def test_the_page_of_the_preview() -> None:
    hmi, said = built("button('A very long text for a button', tag='A', width=60, height=60)")
    hmi.save_preview("preview")
    page = Path("preview/index.html").read_text(encoding="utf-8")
    assert all(title in page for title in ("Test", "Menu", "Pumps"))
    assert len(said) == 1 and "<p>1 warning:</p>" in page
    assert 'stroke="#ff0000" stroke-dasharray=' in to_svg(hmi.screens[0], CM5)
    fits = built("button('A', tag='A')")[0].screens[0]
    assert "stroke-dasharray" not in to_svg(fits, CM5)


@checks("`.cmpv` for a CM5, `.eap9` for the EA9 editor, `.mgp` for C-more Micro")
def test_the_file_of_each_program() -> None:
    from pycmore.live._editors import CM5 as cm5
    from pycmore.live._editors import EA9 as ea9
    from pycmore.live._editors import MICRO as micro

    found = {".cmpv": cm5, ".eap9": ea9, ".mgp": micro}
    assert {suffix: suffix in repr(editor) for suffix, editor in found.items()} == dict.fromkeys(
        found, True
    )


# ---------------------------------------------------------------- what costs time


@checks("pycmore writes none")
def test_no_function_has_a_password() -> None:
    for name in screens.__all__:
        if callable(NAMES[name]) and not isinstance(NAMES[name], type):
            assert "password" not in inspect.signature(NAMES[name]).parameters
    call = "button('A', tag='A', action='set_on', settings={'password': True})"
    with pytest.raises(LayoutError, match="set the password in C-more after the import"):
        built(call)


@checks('pycmore knows a Stop only by `role="stop"`', "Then it warns if something can cover it")
def test_a_covered_stop() -> None:
    def said(role: str) -> str:
        stop = f"button('Stop', tag='S', {role}at=(0, 0, 200, 80), visible='A');"
        return " ".join(built(stop + "text('Info', visible='B', at=(0, 0, 200, 80))")[1])

    assert 'can lie above button "Stop"' in said("role='stop', ")
    assert "can lie above" not in said("")


@checks("are 1, 2, 4, 8 and so on")
def test_the_numbers_of_a_selector() -> None:
    call = "selector('A', tag='A', states={})"
    assert accepts(call.format({1: "a", 2: "b", 4: "c", 8: "d"}), CM5)
    with pytest.raises(LayoutError, match="So the numbers must be 1, 2, 4"):
        built(call.format({1: "a", 2: "b", 3: "c"}))


@checks("may not work on a C-more Micro if two can show at a time")
def test_objects_on_each_other_on_a_micro() -> None:
    pair = "button('A', tag='A', at=(0, 0, 200, 80){}); button('B', tag='B', at=(0, 0, 200, 80){})"
    assert "they share 200 x 80 pixels" in built(pair.format("", ""), MICRO)[1][0]
    one = pair.format(", visible='V'", ", visible=when('V', '==', 0)")
    assert built(one, MICRO)[1] == []


def test_a_low_lookup_and_a_number_without_a_text() -> None:
    low = built("text_lookup('A', tag='A', height=30)", MICRO)[1]
    assert low and "Make it larger" in low[0]
    states = "text_display('A', tag='Level', states={1: 'Filling'})"
    assert ">Filling<" in picture_of(states, 1) and ">Filling<" not in picture_of(states, 3)


def test_the_theme_example_uses_fields_that_exist() -> None:
    (code,) = [each for each in CODE if "replace(PLANT_LIGHT" in each]
    words = set(re.findall(r"(\w+)=", code))
    assert {"value_font", "success"} <= words & {each.name for each in fields(Theme)}
