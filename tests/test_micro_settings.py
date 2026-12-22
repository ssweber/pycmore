"""Compare the settings and the numbers of `pycmore.ea9` with the installed C-more Micro 4.51.

The tests skip if the program is missing, and fail instead if `PYCMORE_MICRO=1`. They start no EA1-PGM.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from micro_bindings import micro_dll, micro_ids  # noqa: E402
from micro_state import PROGRAM  # noqa: E402

from pycmore.ea9._micro import _DATA_TYPES, _FRAME, _VALUES, TYPES  # noqa: E402
from pycmore.ea9._schema import ButtonAction, Condition, Justify  # noqa: E402
from pycmore.tags import TagDataType  # noqa: E402


def _installed(file: Path) -> Path:
    """Return *file*. If it is missing, skip the test, or fail it if `PYCMORE_MICRO=1`."""
    if not file.is_file():
        message = f"C-more Micro is not installed: there is no {file}."
        if os.environ.get("PYCMORE_MICRO") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return file


def _printed(setting: str) -> dict[int, str]:
    """Return the name of each value of *setting*, by its number, as EA1-PGM prints a project."""
    lines = _installed(PROGRAM / "Print.ini").read_text(encoding="cp1252").splitlines()
    found = {}
    for line in lines[lines.index(f"[DISPID_EZ_{setting}]") + 1 :]:
        if line.startswith("["):
            break
        if "=" in line:
            number, _, name = line.partition("=")
            found[int(number)] = name.strip()
    return found


def _ids(name: str) -> set[int]:
    """Return the IDs that the DLL of the type *name* lists."""
    _installed(micro_dll(name))
    found = micro_ids(name)
    assert not isinstance(found, str), found
    return set(found)


@pytest.mark.parametrize("name", TYPES)
def test_the_settings_are_those_of_the_program(name: str) -> None:
    kind = TYPES[name]
    assert kind.settings == _ids(kind.name)


def test_an_action_has_the_number_of_ea1_pgm() -> None:
    # A wrong number changes what a press does to a machine.
    names = {action.value: action.name.replace("_", " ").title() for action in ButtonAction}
    assert _printed("ACTUATORTYPE") == names


@pytest.mark.parametrize("name", TYPES)
def test_a_comparison_has_the_number_of_ea1_pgm(name: str) -> None:
    # The dialog of each type lists the comparisons and stores the position of the chosen one from 0. The
    # list is in the form of Delphi: a byte 6 and the length come before each text.
    signs = {
        Condition.EQUAL: "=",
        Condition.NOT_EQUAL: "<>",
        Condition.LESS: "<",
        Condition.GREATER: ">",
        Condition.LESS_OR_EQUAL: "<=",
        Condition.GREATER_OR_EQUAL: ">=",
    }
    texts = [signs[condition].encode() for condition in sorted(Condition)]
    listed = b"".join(bytes((6, len(text))) + text for text in texts)
    dialog = _installed(PROGRAM / f"OBJPPG_EATx{TYPES[name].name}.dll").read_bytes()
    at = dialog.index(b"cmbCondition\x04Left")
    assert dialog.index(b"Items.Strings\x01" + listed + b"\x00", at) - at < 400


def test_the_other_numbers_are_those_of_ea1_pgm() -> None:
    names = {number: name.partition(" ")[0] for number, name in _printed("DATATYPE").items()}
    assert (names[0], names[1], names[4], names[5]) == ("Signed", "Dec", "BCD", "Float")
    for data_type, number in _DATA_TYPES.items():
        assert TagDataType(data_type).value.startswith(names[number])
    assert _printed("JUSTIFY") == {j.value: j.name.replace("_", " ").title() for j in Justify}
    frames = _printed("DISPLAYFRAMEEX")
    named = {ea9: frames[number or 0] for ea9, number in _VALUES[_FRAME].items()}
    assert named == {0: "None", 1: "Theme", 16: "Line", 25: "Button-1"}


@pytest.mark.parametrize(
    ("name", "arrays"),
    [("RadioButton", {0xB08D, 0xE2A3, 0xE2A8}), ("ScreenSelector", {0xB731})],
)
def test_an_array_has_the_id_of_pycmore(name: str, arrays: set[int]) -> None:
    # The DLL lists 0x388D, 0x6AA3, 0x6AA8 and 0x3F31. A dataclass of pycmore has the IDs of EA9.
    assert arrays <= {key for key in _ids(name) if key & 0x8000}
