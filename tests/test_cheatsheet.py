"""Check `src/pycmore/cmore-cheatsheet.md`, the cheat sheet for screens.

`PROOF` has each sentence of the sheet, word for word, with what proves it. So every edit of a sentence fails
until somebody has looked at the proof. For a proof in another file, the test checks only that its words are
still there. Many of these are tests that run C-more, or notes about a run.

The other tests run each call of the table of objects, and compare the panels, the roles and the names with the
code. `test_docs.py` runs the examples.

Nothing checks the column "What it is for", the headings, the comments in the examples and the words around the
names in the other tables. Read them yourself when you change them or review a change.
"""

from __future__ import annotations

import ast
import decimal
import inspect
import re
import sys
import typing
import warnings
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

import pycmore
from pycmore import _agents, screens
from pycmore.cli import _parser
from pycmore.ea9._fonts import MICRO_FONTS
from pycmore.ea9._images import PictureFile, png_of
from pycmore.ea9._object import StyledObject
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._schema import ActionName, FrameName, LabelPosition
from pycmore.ea9.kinds import FUNCTIONS
from pycmore.ea9.micro import _micro_problems
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import BUTTONS, MEANINGS, STATES
from pycmore.screens import PLANT_LIGHT, LayoutError, PanelSize, Theme
from pycmore.tags import Device, DeviceKind, Tag, TagDataType

from .ea9_reports import whole_texts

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
    "ActionName FrameName LanguageProblem MicroMessage PanelSize PasswordGroup ScreenProject Theme "
    "check_languages read_ea9 read_micro write_script".split()
)

# Below each sentence of the sheet are its proofs: a test of this file, or another file and words in it.
# `ADVICE` is only for a sentence that states no fact about pycmore or C-more.
PROOF = """
Screens for a CM5, an EA9 panel or a C-more Micro in Python.
    ADVICE
More: [the guide](https://pyrung.com/pycmore/guides/screens/) and [examples to copy](https://pyrung.com/pycmore/guides/examples/).
    ADVICE
`python -m pydoc pycmore.screens.button` prints the help of `button`.
    tests/test_screens.py: def test_every_name_has_a_docstring_without_private_modules
`Device`, `Tag` and `read_tags_csv` are in `pycmore`.
    test_the_sheet_names_every_public_name
All other names of pycmore on this page are in `pycmore.screens`.
    test_the_sheet_names_every_public_name
Always pass `tags=`, so that pycmore finds a wrong name.
    test_a_wrong_name
`workspace=` is the folder of `pycmore pull plant`.
    test_the_commands_exist
    tests/test_ea9_devices.py: def test_a_bit_of_an_unknown_plc_goes_from_the_workspace_to_the_file
The file then has the PLCs of your project.
    tests/test_ea9_devices.py: def test_the_plcs_of_a_project_keep_their_numbers
Without a project, leave it out.
    test_the_writers_accept_every_call
`preview/index.html` has all screens and warnings.
    test_the_page_of_the_preview
A red dashed outline marks a text that does not fit.
    test_the_page_of_the_preview
A `LayoutWarning` says what helps, and pycmore still writes the file.
    test_a_writer_replaces_a_file_also_after_a_warning
A `LayoutError` ends the script.
    test_a_writer_replaces_a_file_also_after_a_warning
`write_ea9` and `write_micro` need Windows.
    test_the_writers_need_windows
They replace a file without asking.
    test_a_writer_replaces_a_file_also_after_a_warning

Pass the panel of your project, because an import does not scale the screens.
    docs/research/screen-import-tags.md: did not scale the objects
    docs/research/screen-import-tags.md: a screen for 480 x 272 pixels into a project for 272 x 480 without a message
For portrait, write `PANEL_4IN.portrait`.
    test_the_panels
Below the title bar, a 7 inch panel has room for 4 rows of 4 buttons, and a 4 inch panel for 3 rows of 4.
    test_the_room_for_buttons
An object to press should have at least 60 x 60 pixels, or 40 x 40 on a panel of 320 x 240.
    test_the_size_to_touch
On a C-more Micro, a screen can have 64 objects plus 255 texts and shapes.
    test_the_most_objects_on_a_screen_of_a_micro

`Device` makes a `"click"`, `"click serial"`, `"productivity"`, `"productivity serial"` or `"do-more"` (also for a BRX).
    test_the_devices
For any other PLC, use `read_tags_csv`.
    tests/test_ea9_devices.py: def test_a_bit_of_an_unknown_plc_goes_from_the_workspace_to_the_file
The second argument is the name of the PLC in C-more.
    test_the_devices
    tests/test_ea9_devices.py: def test_a_wrong_device_gets_the_line_to_write
Without it, the name is `DEV001`.
    test_the_devices
The types are `Discrete`, `Signed_int_16`, `Signed_int_32`, `Unsigned_int_16`, `Unsigned_int_32`, `BCD_int_16`, `BCD_int_32`, `Floating_PT_32` and `Ascii_String`.
    test_the_data_types
Pass only the tags that the screens need.
    ADVICE
The import adds every one to your project.
    docs/research/screen-import-tags.md: **Tags that no object uses** are imported too.

`Screen`, `column` and `group` place their objects from top to bottom.
    test_the_blocks_that_place_from_top_to_bottom
Without `width=` and `height=`, an object has the standard size for the panel.
    tests/test_ea9_layout.py: def test_an_object_has_its_standard_size_until_it_grows
A `bar` with `look="up"` is then 320 pixels high, a `trend` 240 and a `gauge` 200.
    test_the_standard_heights
On a 4 or 6 inch panel, they have about 172, 196 and 128.
    test_the_standard_heights
`grow=1` fills the space that is left, and `grow=2` gets twice as much.
    tests/test_ea9_layout.py: def test_grow_divides_and_fills
`horizontal="stretch"` fills only the width, and `vertical="stretch"` only the height.
    tests/test_ea9_sizes.py: def test_stretch_in_a_grid
`to=`, `back=` and `next=` accept the title or the number of a screen.
    test_a_screen_has_a_title_and_a_number
`Popup(201, "Pump 1", tag="Show_Pump1")` is a block like `Screen`, for a window that is open while the bit is on.
    test_the_popup
    tests/test_simulator_live.py: def test_a_screen_button_in_a_window_changes_the_panel
It has a Close button.
    test_the_popup
A `screen_button` to its title turns the bit on.
    tests/test_ea9_popup_windows.py: def test_a_screen_button_to_a_popup_turns_its_bit_on
If only the PLC does that, pass the screen as `over=`.
    test_the_popup
A C-more Micro has no `Popup`.
    test_the_popup

The first argument is the label above the object, or the text on a button.
    test_the_first_argument
`""` is no label.
    test_the_first_argument
Every call works on a CM5 and an EA9 panel.
    test_each_call_works_where_the_table_says
Each also accepts `width=`, `height=`, `grow=`, `at=`, `visible=`, `style=`, `name=` and `settings=`, but a `line` has only a length.
    test_every_object_accepts_the_common_arguments
`settings=` is for [the options that have no argument of their own](https://pyrung.com/pycmore/reference/api/screen-settings/), as in `lamp("Fault", tag="Fault", settings={"label.position": "bottom"})`.
    test_the_settings

The first five are for `lamp`, `text`, `box`, `circle`, `line`, `roles=` and `zones=`.
    test_the_roles
A `button` accepts all nine.
    test_the_roles
A `lamp` has the color while its bit is on.
    test_when_a_role_shows
A `button` always has it.
    test_when_a_role_shows
With `lamp=`, it has the color of `secondary` while that bit is off, except a `stop`.
    test_when_a_role_shows

`action=` is `"momentary_on"`, `"momentary_off"`, `"toggle"`, `"set_on"` or `"set_off"`.
    test_the_actions
**The default is `"momentary_on"`: the bit is on only during the press.**
    test_the_actions
    tests/test_simulator_live.py: def test_a_press_that_is_shorter_than_press_delay_does_nothing
With `"toggle"`, pass `on=` too.
    test_the_actions
`button("Start", tag="P1_Start", lamp="P1_Run", on="Running")` writes one bit and shows another.
    test_the_actions
`press_delay=2` asks for a press of 2 seconds.
    tests/test_simulator_live.py: def test_a_press_that_is_shorter_than_press_delay_does_nothing

`visible=` accepts a bit, or one comparison of a tag with a number.
    test_visible
For "and" and "or", let the PLC calculate a bit.
    ADVICE

Many PLCs store 50.5 as 505.
    ADVICE
With `decimals=1`, an object shows it as 50.5.
    test_decimals
Its `limits=` and `zones=` are what the operator reads.
    test_decimals
    tests/test_simulator_live.py: def test_the_zones_of_a_gauge_with_decimals_are_what_the_operator_sees
**`when`, `trend`, `up_down`, `recipe_button`, `recipe_table_button` and `save_preview(values=)` use the number in the tag: 505.** Or pass what the operator reads: `decimal.Decimal("50.5")`.
    test_the_number_in_the_tag

The themes are `PLANT_LIGHT`, `PLANT_LIGHT_PLAIN_BUTTONS`, `PLANT_DARK`, `CLASSIC`, `MATERIAL_LIGHT` and `MATERIAL_DARK`.
    test_the_themes_and_the_font_argument
`font=` is for an object with a text, or for a block such as `Panel` or `row`.
    test_the_themes_and_the_font_argument
`Colors` uses the numbers 0 to 127 of [this table](https://pyrung.com/pycmore/reference/api/screen-settings/#colors).
    test_the_colors
    docs/gen_reference.py: Return the colors 0 to 127 as an HTML table
A C-more Micro has only Arial and the KOYO and DSEG fonts.
    test_the_fonts_of_a_micro
The frames `simple`, `raised` and `double` are for every panel.
    test_the_frames

A CM5 or an EA9 panel shows the messages and the alarms of your project.
    docs/research/ea9-architecture.md: A message object and an alarm list then show those.
`write_ea9` writes none.
    test_messages_and_alarms

Open a copy of the project file, because C-more can save by itself.
    docs/guides/recovery.md: It seemed to save one open project by itself, twice
    docs/guides/recovery.md: With Auto Save at 5 minutes, it wrote a push into the `.eap9` file 5 minutes later.
If it has another file name, run `pycmore pull plant --force` once.
    tests/test_cli.py: def test_pull_replaces_a_workspace_of_another_project_only_with_force
    docs/guides/screens-import.md: If the copy has another file name than the last one, run `pycmore pull plant --force` once
Run `pycmore add-screens pump.eap9 plant` and `pycmore push plant`.
    test_the_commands_exist
They add the tags that your project lacks.
    tests/test_cli_add_screens_live.py: def test_an_import_does_what_add_screens_said
Save the project.
    docs/guides/recovery.md: pycmore does not save the project that you have open.
Only for a CM5, run `pycmore convert-screens pump.eap9`.
    test_the_commands_exist
    docs/research/ea9-architecture.md: C-more refuses an `.eap9` there
    docs/research/ea9-architecture.md: The EA9 editor 6.80 imports our `.eap9` file without a conversion.
It makes `pump.cmpv`.
    tests/test_cli_convert.py: def test_it_writes_the_result_next_to_the_source
In C-more, choose File > Import > Project Data and open the file.
    docs/research/screen-import-tags.md: The import was File > Import > Project Data
    docs/research/micro-screens.md: EA1-PGM 4.51 imported messages with File > Import > Project Data
Tick Screen Data and Tag Name Database, and nothing else.
    docs/research/ea9-architecture.md: if only Screen Data and Tag Name Database are ticked
    docs/research/micro-screens.md: Without the tick, the project kept its own messages and got none.
Without the second tick, new tags get no address.
    docs/research/ea9-architecture.md: | Not ticked | None | C-more adds an internal tag with no address |
Select all screens and press OK.
    docs/guides/screens-import.md: Without the second tick, new tags get no address in the PLC. Select all screens and press OK.
To start the panel with a new screen such as 101, set the Start Screen Number under Setup > Panel Manager, in C-more 9.03 under Home > Panel Manager.
    docs/research/micro-screens.md: The panel starts with the screen of the Start Screen Number
    docs/research/micro-screens.md: The menu items are from the menus in the three EXE files, and Home > Panel Manager from a picture of C-more 9.03.
    docs/guides/screens-import.md: It is under Home in C-more 9.03 and under Setup in the other two programs.
For a new C-more Micro panel, the `.mgp` file is the whole project.
    tests/test_micro_project_live.py: def test_ea1_pgm_keeps_every_setting_and_tag
Its Start Screen Number is 1, so give your first screen the number 1.
    docs/research/micro-screens.md: The Panel Manager showed the Start Screen Number 1 for a file of `write_micro` that had only the screens 101 and 102.
For a new CM5 or EA9 panel, first make a project for your panel type in C-more.
    docs/guides/screens-import.md: is only for an import, because it is always a project for a 7 inch panel
It has an empty screen 1, so do step 5.
    docs/guides/screens-import.md: A new project has an empty screen 1 already.

**A screen number that is taken.** The new screen gets another number.
    docs/research/screen-import-tags.md: Both programs gave the screens 1 and 2 of the file the free numbers 3 and 4.
    docs/research/ea9-architecture.md: C-more gives an imported screen another number if its number is taken.
In the EA9 editor and in C-more Micro, your buttons then open the old screen.
    docs/research/screen-import-tags.md: A button to screen 2 still went to screen 2, the old one.
Use free numbers, such as 101.
    ADVICE
An import only adds screens, so first delete those of the last import.
    tests/test_ea9_import_live.py: def test_an_import_into_a_c_more_9_03_project_changes_the_buttons
    docs/research/micro-screens.md: After that, EA1-PGM imported the same file again, deleted the renamed screens
**Message Database.** Never tick it in C-more Micro.
    docs/research/micro-screens.md: the messages 1, 2 and 3 of the import became 10, 11 and 12
If a number is taken, your message gets another one without a warning.
    docs/research/micro-screens.md: EA1-PGM gave no warning.
`add-screens` and `push` bring the messages.
    tests/test_cli_add_screens_programs.py: def test_a_message_that_the_project_lacks_goes_into_messages_json
**Alarms of a C-more Micro.** An import leaves them behind.
    tests/test_micro_project_live.py: def test_an_import_leaves_the_alarms_behind
Close C-more Micro and use `pycmore push --alarms` or `write_micro_alarms`.
    tests/test_micro_alarm_file.py: def test_the_example_of_the_guide
    tests/test_cli_alarms.py: def test_pull_diff_and_push
    tests/test_cli_alarms.py: def test_push_refuses_while_c_more_micro_is_open
**Recipe tables.** An import into C-more 9.03 keeps an old table with the same name.
    docs/research/ea9-architecture.md: sheet with that name, C-more keeps it, shows no message
**Passwords.** `password="Managers"` locks a `Screen`, but not the start screen or a `Popup`.
    tests/test_ea9_passwords.py: def test_the_file_has_the_groups
    tests/test_simulator_micro_password_live.py: def test_the_simulator_asks_for_the_password_of_a_group_after_an_import
    tests/test_simulator_micro_password_live.py: The start screen shows without a password.
    test_a_password
Set the group's password in C-more.
    docs/research/micro-screens.md: The passwords of the groups are not in the screens.
**Stop.** pycmore knows a Stop only by `role="stop"`.
    test_a_covered_stop
Then it warns if something can cover it.
    test_a_covered_stop
No button below an open `Popup` works without `modal=False`, so put a Stop into the window.
    tests/test_simulator_live.py: def test_a_modal_window_blocks_the_screen_and_takes_the_keypad
    tests/test_simulator_live.py: def test_a_touch_on_an_empty_part_of_a_modeless_window_presses_nothing
**Outputs.** If a button and the PLC program both write `Y1`, the press has no lasting effect.
    docs/guides/screens-objects.md: If the PLC program writes it too, the press has no effect or only a short one.
Let the button write a bit such as `C1`.
    docs/guides/screens-objects.md: give each button a bit of its own, such as C1
**A number without a text.** `text_display` is then empty.
    test_a_number_without_a_text
    tests/test_simulator_live.py: def test_a_text_display_shows_the_text_of_a_bit_and_of_a_number
Give each number that the PLC can write a text, also 0.
    ADVICE
**A `valve`** shows MOVING if both switches are off, and also if both are on.
    tests/test_simulator_live.py: def test_a_valve_shows_each_state_of_its_two_switches
**A `trend` on a C-more Micro** is empty each time that its screen opens.
    tests/test_simulator_micro_trends_live.py: def test_the_graph_of_a_micro_starts_again_when_its_screen_opens
**A button on a screen is no emergency stop.** Test each screen on the panel.
    ADVICE
"""


def proofs() -> dict[str, list[str]]:
    """Return the proofs of each sentence in `PROOF`."""
    found: dict[str, list[str]] = {}
    for line in filter(None, PROOF.splitlines()):
        if line.startswith("    "):
            found[[*found][-1]].append(line.strip())
        else:
            found[line] = []
    return found


def sentences() -> list[str]:
    """Return each sentence of the sheet that is not in a table, a heading or an example.

    The bold words at the start of a point belong to its first sentence.
    """
    found = []
    for line in PROSE.splitlines():
        if line and not line.startswith(("#", "|")):
            line = re.sub(r"^(- |\d\. )", "", line)
            found += re.split(r"(?<=\.) +(?=[A-Z*`]|pycmore)", line)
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


def same(sheet: object, code: object, what: str) -> None:
    """Check that the sheet says *sheet* where pycmore has *code*."""
    assert sheet == code, (
        f"Correct {what} in {SHEET.name}, or in the code. The sheet has {sheet}, and pycmore has {code}."
    )


def built(
    code: str | Callable[[], object], size: PanelSize = CM5, **options: Any
) -> tuple[Any, list[str]]:
    """Run *code* on a screen of *size*. Return the panel and the warnings."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with screens.Panel(size, **options) as hmi:
            with screens.Screen(1, "Test"):
                exec(code, dict(NAMES)) if isinstance(code, str) else code()
            for number, title in ((2, "Menu"), (3, "Pumps")):
                with screens.Screen(number, title):
                    screens.text(title)
    return hmi, whole_texts(caught)


def last(code: str, size: PanelSize = CM5, **options: Any) -> Any:
    """Return the last object that *code* adds."""
    return built(code, size, **options)[0].screens[0].objects[-1]


def accepts(code: str, size: PanelSize, **options: Any) -> bool:
    """Return whether `Panel` accepts *code*, and for a C-more Micro also `write_micro`."""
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


def test_each_sentence_has_its_proof() -> None:
    there, known = sentences(), proofs()
    lines = [f"In the sheet, but not in PROOF: {each}" for each in there if each not in known]
    for each, proof in known.items():
        if each not in there:
            lines.append(f"In PROOF, but not in the sheet: {each} Its proof: {'; '.join(proof)}")
    lines.append(
        "Look at the proof of each sentence that you changed. If it still shows what the sentence says, copy the "
        "sentence into PROOF. Otherwise name a proof that shows it, or correct the sentence."
    )
    assert len(lines) == 1, "\n".join(lines)


@pytest.mark.parametrize("sentence", proofs())
def test_the_proof_exists(sentence: str) -> None:
    found = proofs()[sentence]
    assert found, f"Name what proves this sentence in PROOF, or write ADVICE: {sentence}"
    for proof in found:
        file, _, words = proof.partition(": ")
        if words:
            text = (ROOT / file).read_text(encoding="utf-8")
            there = " ".join(words.split()) in " ".join(text.split())
        else:
            there = proof == "ADVICE" or proof.startswith("test_") and proof in globals()
        assert there, (
            f"There is no {proof!r} any more. It was the proof of this sentence of {SHEET.name}: {sentence} "
            "Name another proof in PROOF, or correct the sentence."
        )


def test_the_sheet_is_short() -> None:
    count = len([word for word in TEXT.split() if re.search(r"\w", word)])
    assert count < MAX_WORDS, f"{SHEET.name} has {count} words. Cut it below {MAX_WORDS}."


def test_the_sheet_names_every_public_name() -> None:
    used = set(re.findall(r"\w+", " ".join([*CODE, *quoted(PROSE)])))
    missing = set(screens.__all__) - used
    assert missing == LEFT_OUT, (
        f"Add these names to {SHEET.name} or to LEFT_OUT: {sorted(missing - LEFT_OUT)}. "
        f"Remove these from LEFT_OUT: {sorted(LEFT_OUT - missing)}."
    )
    code = "\n".join([*CODE, *(call for row in objects() for call in quoted(row[0]))])
    names = {node.id for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Name)}
    other = {name for name in names if name in pycmore.__all__ and name not in screens.__all__}
    same({"Device", "Tag", "read_tags_csv"}, other, "the names to import from pycmore")


def test_the_commands_exist() -> None:
    found = [each.split()[1:] for each in quoted(PROSE) if each.startswith("pycmore ")]
    assert len(found) == 6
    for argv in found:
        _parser().parse_args(argv)  # It exits if there is no such command.


@pytest.mark.parametrize("micro", [False, True], ids=["write_ea9", "write_micro"])
def test_a_writer_replaces_a_file_also_after_a_warning(micro: bool) -> None:
    writer = screens.write_micro if micro else screens.write_ea9
    size, file = (MICRO, Path("mine.mgp")) if micro else (CM5, Path("mine.eap9"))
    hmi, said = built("text('Temperature', width=20, height=20)", size)
    assert len(said) == 1 and "Make it" in said[0]
    file.write_bytes(b"mine")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        writer(file, hmi)
    assert file.stat().st_size > 1000
    with pytest.raises(LayoutError):
        built("lamp('A', tag='A', role='primary')", size)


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


def test_a_wrong_name() -> None:
    call = "button('A', tag='Strat')"
    assert accepts(call, CM5) and not accepts(call, CM5, tags=[Tag("Start", "Discrete")])


# ---------------------------------------------------------------- panels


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
    sizes = {name: (size.width, size.height) for name, size in SIZES.items()}
    same(found, sizes, "the table of the panels")
    portrait = screens.PANEL_4IN.portrait
    assert (portrait.width, portrait.height) == (272, 480)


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


def test_the_size_to_touch() -> None:
    assert {(size.touch, (size.width, size.height) == (320, 240)) for size in SIZES.values()} == {
        (60, False),
        (40, True),
    }


def test_the_most_objects_on_a_screen_of_a_micro() -> None:
    """The parts of the title bar count too, so the screen has none."""

    def problems(count: int, add: Callable[..., None]) -> list[str]:
        with screens.Panel(MICRO) as hmi, screens.Screen(1, "Test", title_bar=False):
            for n in range(count):
                add(n, at=(n % 30 * 16, n // 30 * 16, 16, 16))
        return [*_micro_problems(hmi.screens, fitted=True)]

    def button(n: int, **options: Any) -> None:
        screens.button("", tag=f"T{n}", **options)

    def text(n: int, **options: Any) -> None:
        screens.text("A", **options)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for add, most in ((button, 64), (text, 255)):
            assert problems(most, add) == []
            (problem,) = problems(most + 1, add)
            assert f"The most in C-more Micro is {most}." in problem


# ---------------------------------------------------------------- tags


def test_the_devices() -> None:
    kinds = re.findall(r'`"([^"]+)"`', sentence("`Device` makes a"))
    same(kinds, [*typing.get_args(DeviceKind)], "the kinds of `Device`")
    parameters = [*inspect.signature(Device).parameters.values()]
    assert (parameters[1].name, parameters[1].default) == ("name", "DEV001")
    # "also for a BRX"
    with pytest.raises(ValueError, match="BRX"):
        Device("brx")  # ty: ignore[invalid-argument-type]


def test_the_data_types() -> None:
    types = {each.value for each in TagDataType}
    same(set(quoted(sentence("The types are"))), types, "the types of a tag")


# ---------------------------------------------------------------- places


def test_the_blocks_that_place_from_top_to_bottom() -> None:
    for block in ("if True", "with column()", "with group('G')"):  # The first one is the screen.
        code = f"{block}:\n  button('A', tag='A')\n  button('B', tag='B')"
        a, b = built(code)[0].screens[0].objects[-2:]
        assert a.rect.x == b.rect.x and a.rect.bottom <= b.rect.y, block


def test_the_standard_heights() -> None:
    objects = ("bar('A', tag='A', limits=(0, 9), look='up')", "trend('A', tag='A', limits=(0, 9))")
    objects += ("gauge('A', tag='A', limits=(0, 9))",)
    for name, size in SIZES.items():
        found = [last(code, size).rect.height for code in objects]
        if min(size.width, size.height) >= 480:
            same([320, 240, 200], found, f"the standard heights on {name}")
        elif name == "PANEL_EA3_6IN":
            same([172, 164, 128], found, f"the standard heights on {name}")
        else:
            same([172, 196, 128], found, f"the standard heights on {name}")


@pytest.mark.parametrize("size", [CM5, MICRO])
def test_a_screen_has_a_title_and_a_number(size: PanelSize) -> None:
    def screens_of(target: int | str) -> tuple[Any, ...]:
        with screens.Panel(size) as hmi:
            with screens.Screen(1, "Menu", back=target, next=target):
                screens.screen_button("Go", to=target)
            with screens.Screen(7, "Pumps"):
                screens.text("Pumps")
        return hmi.screens

    assert screens_of(7) == screens_of("Pumps")


def test_the_popup() -> None:
    call = next(each for each in quoted(PROSE) if each.startswith("Popup("))

    def window(size: PanelSize, more: str = "") -> Any:
        with screens.Panel(size) as hmi:
            with screens.Screen(1, "Pumps"):
                pass
            with eval(f"{call[:-1]}{more})", dict(NAMES)):
                screens.text("Speed")
        return hmi.screens[1]

    texts = [obj.on.text for obj in window(CM5, ", over='Pumps'").objects if hasattr(obj, "on")]
    assert texts == ["Close"]
    with pytest.raises(LayoutError, match="no button on a screen turns 'Show_Pump1' on"):
        window(CM5)
    with pytest.raises(LayoutError, match="Use a screen with back= instead"):
        window(MICRO, ", over='Pumps'")


# ---------------------------------------------------------------- the objects


def objects() -> list[list[str]]:
    return table("| Call | What it is for | C-more Micro |")


def calls(cell: str) -> list[str]:
    found = quoted(cell)
    assert ", ".join(f"`{call}`" for call in found) == cell
    return found


def function_of(call: str) -> str:
    return call.partition("(")[0]


@pytest.mark.parametrize("row", objects(), ids=lambda row: row[0])
def test_each_call_works_where_the_table_says(row: list[str]) -> None:
    cell, _, micro = row
    for call in calls(cell):
        for size in (CM5, EA9):
            assert built(call, size)[1] == []
        same(micro == "yes", accepts(call, MICRO), f'the column "C-more Micro" of {call}')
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
        with screens.Panel(MICRO if micro else CM5) as hmi:
            for number, call in enumerate((c for row in rows for c in calls(row[0])), start=10):
                with screens.Screen(number, str(number)):
                    exec(call, dict(NAMES))
            for number, title in ((2, "Menu"), (3, "Pumps")):
                with screens.Screen(number, title):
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
    names = {function_of(call) for row in objects() for call in calls(row[0])}
    same(names, set(FUNCTIONS), "the table of the objects")


def test_the_first_argument() -> None:
    assert last('lamp("Pump", tag="Run")').label.text == "Pump"
    assert not last('lamp("", tag="Run")').label.shown
    assert last('button("Jog", tag="Jog")').on.text == "Jog"


@pytest.mark.parametrize("size", [CM5, EA9, MICRO])
def test_every_object_accepts_the_common_arguments(size: PanelSize) -> None:
    *words, line = quoted(sentence("Each also accepts"))
    assert line == "line"
    values = {
        "width=": "230",
        "height=": "210",
        "grow=": "1",
        "at=": "(0, 0, 230, 210)",
        "visible=": "'Show'",
        "style=": "Style()",
        "name=": "'X1'",
        "settings=": "{}",
    }
    assert words == [*values]
    for cell, _, micro in objects():
        for call in calls(cell) if micro == "yes" or not size.micro else ():
            for word, value in values.items():
                if call == "line()" and word in ("height=", "grow="):
                    assert not accepts(f"line({word}{value})", size)
                elif word not in call:
                    if size.micro and "states=" in call and call.startswith("text_display"):
                        value = value.replace("'Show'", "when('Step', '!=', 2)")
                    # Every call has an argument before this one, except `alarm_list()` and `line()`.
                    code = f"{call[:-1]}{'' if call.endswith('()') else ', '}{word}{value})"
                    assert accepts(code, size), code


def test_the_settings() -> None:
    call = next(each for each in quoted(PROSE) if "settings={" in each)
    for size in (CM5, EA9, MICRO):
        assert last(call, size).label.position == LabelPosition.BOTTOM
    with pytest.raises(LayoutError, match="Use action= instead"):
        built("button('A', tag='A', settings={'action': 'toggle'})")


# ---------------------------------------------------------------- roles and buttons


def test_the_roles() -> None:
    meanings = {quoted(role)[0]: meaning for role, meaning in table("| Role | Meaning |")}
    words = {role: text.removesuffix(", such as a pump") for role, text in MEANINGS.items()}
    same(meanings, words, "the table of the roles")
    rows = [*meanings]
    same(rows[:5], [*STATES], "the first five roles")
    assert set(rows) == set(BUTTONS) and len(rows) == 9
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


@pytest.mark.parametrize("role", BUTTONS)
@pytest.mark.parametrize("size", [CM5, MICRO])
def test_when_a_role_shows(size: PanelSize, role: str) -> None:
    color, other = (PLANT_LIGHT.colors(each).back for each in (role, "secondary"))

    def shown(code: str) -> tuple[int, int]:
        obj = last(code.format(role), size)
        return obj.off.back_color, obj.on.back_color

    if role in STATES:
        off, on = shown("lamp('A', tag='A', role='{}')")
        assert off != color and on == color
    assert shown("button('A', tag='A', role='{}')") == (color, color)
    off = color if role == "stop" else other
    assert shown("button('A', tag='A', role='{}', lamp='B', on='B')") == (off, color)


def test_the_actions() -> None:
    names = re.findall(r'`"(\w+)"`', sentence("`action=` is"))
    same(sorted(names), sorted(typing.get_args(ActionName)), "the words for `action=`")
    default = last("button('A', tag='A')")
    assert default == last("button('A', tag='A', action='momentary_on')")
    toggle = last("button('A', tag='A', action='toggle')")
    assert toggle.on == toggle.off
    hmi, said = built("button('A', tag='A', action='toggle')")
    assert "looks the same while 'A' is on and off" in said[0]
    pair = next(each for each in quoted(PROSE) if "lamp=" in each and each.startswith("button("))
    obj = last(pair)
    assert (obj.tag, obj.lamp) == ("P1_Start", "P1_Run")


def test_visible() -> None:
    tags = [Tag("Bit", "Discrete"), Tag("Word", "Signed_int_16")]
    for size in (CM5, MICRO):
        for condition in ("'Bit'", "when('Word', '>', 1)"):
            assert accepts(f"text('A', visible={condition})", size, tags=tags)


# ---------------------------------------------------------------- numbers


TANK = [Tag("Level", "Signed_int_16")]


def picture_of(code: str, value: object) -> str:
    hmi, _ = built(code, tags=TANK)
    (first, *_) = hmi.save_preview("preview", values={"Level": value})
    return first.read_text(encoding="utf-8")


def test_decimals() -> None:
    assert "50.5<" in picture_of("numeric_display('A', tag='Level', decimals=1)", 505)
    entry = last("numeric_entry('A', tag='Level', decimals=1, limits=(0, 100))", tags=TANK)
    assert (entry.range.minimum, entry.range.maximum) == (0, 100)


@pytest.mark.parametrize(
    "call",
    [
        "text('A', visible=when('Level', '>', {}))",
        "trend('A', tag='Level', limits=(0, {}))",
        "up_down('A', tag='Level', step={0}, limits=(0, {0}))",
        "recipe_button('A', values={{'Level': {}}})",
        "recipe_table_button('A', sheet='A', recipes={{'B': {{'Level': {}}}}})",
    ],
)
def test_the_number_in_the_tag(call: str) -> None:
    named = quoted(sentence("use the number in the tag: 505"))
    functions = ["when", "trend", "up_down", "recipe_button", "recipe_table_button"]
    assert named[:-1] == [*functions, "save_preview(values=)"]
    assert Decimal("50.5") == eval(named[-1], {"decimal": decimal})
    shown = "numeric_display('N', tag='Level', decimals=1);"
    raw = last(shown + call.format(505), tags=TANK)
    code = "from decimal import Decimal\n" + shown + call.format('Decimal("50.5")')
    assert raw == last(code, tags=TANK)
    assert picture_of(shown, 505) == picture_of(shown, Decimal("50.5"))


# ---------------------------------------------------------------- looks


def test_the_themes_and_the_font_argument() -> None:
    themes = {name for name, value in NAMES.items() if isinstance(value, Theme)}
    same(set(quoted(sentence("The themes are"))), themes, "the themes")
    for name in quoted(sentence("`font=` is for an object with a text"))[1:]:
        assert "font" in inspect.signature(NAMES[name]).parameters
    assert accepts("button('A', tag='A', font=Font('Arial', 20))", CM5)


def test_the_colors() -> None:
    assert len(PALETTE) == 128 and screens.Colors(0, 127)
    with pytest.raises(ValueError, match="0 to 127"):
        screens.Colors(0, 128)


def test_the_fonts_of_a_micro() -> None:
    names = set(re.findall(r"Arial|KOYO|DSEG", sentence("A C-more Micro has only")))
    same(names, {re.sub(r"\d.*", "", name) for name in MICRO_FONTS.text}, "the fonts of a Micro")


def test_the_frames() -> None:
    frames = quoted(sentence("The frames `simple`"))
    assert set(frames) <= set(typing.get_args(FrameName))
    for frame in frames:
        for size in (CM5, EA9, MICRO):
            for call in ("button('A', tag='A', {})", "numeric_display('A', tag='A', {})"):
                assert built(call.format(f"style=Style(frame='{frame}')"), size)[1] == []


# ---------------------------------------------------------------- messages and files


def test_messages_and_alarms() -> None:
    assert not {"messages", "alarms"} & inspect.signature(screens.write_ea9).parameters.keys()


def test_the_page_of_the_preview() -> None:
    hmi, said = built("button('A very long text for a button', tag='A', width=60, height=60)")
    hmi.save_preview("preview")
    page = Path("preview/index.html").read_text(encoding="utf-8")
    assert all(title in page for title in ("Test", "Menu", "Pumps"))
    assert len(said) == 1 and "<p>1 warning:</p>" in page
    assert 'stroke="#ff0000" stroke-dasharray=' in to_svg(hmi.screens[0], CM5)
    fits = built("button('A', tag='A')")[0].screens[0]
    assert "stroke-dasharray" not in to_svg(fits, CM5)


# ---------------------------------------------------------------- what costs time


def test_a_password() -> None:
    call = "button('A', tag='A', action='set_on', settings={'password': True})"
    with pytest.raises(
        LayoutError, match="set the password of the object in C-more after the import"
    ):
        built(call)


def test_a_covered_stop() -> None:
    def said(role: str) -> str:
        stop = f"button('Stop', tag='S', {role}at=(0, 0, 200, 80), visible='A');"
        return " ".join(built(stop + "text('Info', visible='B', at=(0, 0, 200, 80))")[1])

    assert 'can lie above button "Stop"' in said("role='stop', ")
    assert "can lie above" not in said("")


def test_a_number_without_a_text() -> None:
    states = "text_display('A', tag='Level', states={1: 'Filling'})"
    assert ">Filling<" in picture_of(states, 1) and ">Filling<" not in picture_of(states, 3)
