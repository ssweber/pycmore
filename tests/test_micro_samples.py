"""Check the `.mgp` format against the sample projects that the installed C-more Micro came with.

The samples belong to AutomationDirect, so they are not in the repository. The tests read them
from the program's folder. They skip if it is missing, and fail instead if `PYCMORE_MICRO=1`.
They run no program.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from pycmore.ea9._container import MICRO, format_container, parse_container, version_text
from pycmore.ea9._fonts import add_fonts
from pycmore.ea9._records import ObjectRecord, format_project, parse_project

SAMPLES = Path(r"C:\Program Files (x86)\AutomationDirect\C-more micro\Project")
HASHES: dict[str, str] = {
    "EA3-T4CL Example 3.mgp": "f5128ddaa25aaefcf00663ace1ca489339d508a69c7cd8e2849aeadd6c7de32a",
    "Example1.mgp": "d313ba9145ca900177575a5e6f9fb40cb8b399030648f4746f88bb1432b3cfb1",
    "Example2.mgp": "c1e9b8b2820603f974019446887c294685877f3ab133442f5df7573eb49a2565",
    "Screen examples.mgp": "24f08072babbf61ccd641b071a4cf404c9847317d26a2eea5c18232675dd67dd",
    "Tutorial CMM318.mgp": "668e9cdcfd057b02e02c3bca4d40be4e8644042adae017bacdf1d25d166638c6",
}


@pytest.fixture(scope="module")
def folder() -> Path:
    if not SAMPLES.is_dir():
        message = f"The samples of C-more Micro are not at {SAMPLES}."
        if os.environ.get("PYCMORE_MICRO") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return SAMPLES


def _sample(folder: Path, name: str) -> bytes:
    data = (folder / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == HASHES[name], f"{name} is not the known sample."
    return data


def _flat(objects: tuple[ObjectRecord, ...]) -> Iterator[ObjectRecord]:
    for obj in objects:
        yield obj
        yield from _flat(obj.children or ())


@pytest.mark.parametrize("name", sorted(HASHES))
def test_a_sample_rebuilds(folder: Path, name: str) -> None:
    data = _sample(folder, name)
    assert format_container(parse_container(data, MICRO), MICRO) == data
    assert format_project(parse_project(data, MICRO), MICRO) == data


def test_a_font_that_c_more_does_not_ship_is_read_and_stays(folder: Path) -> None:
    section = parse_container(_sample(folder, "EA3-T4CL Example 3.mgp"), MICRO).sections[0]
    assert section is not None
    written, fonts = add_fonts(section, [])
    assert written == section
    assert [(f.size, f.bold) for f in fonts if f.name == "Calibri"] == [(10, False), (9, True)]


def test_the_totals_of_the_five_samples(folder: Path) -> None:
    objects: list[ObjectRecord] = []
    versions = set()
    for name in HASHES:
        data = _sample(folder, name)
        versions.add(version_text(parse_container(data, MICRO).version))
        for screen in parse_project(data, MICRO).screens:
            objects.extend(_flat(screen.objects))
    assert versions == {"4.31", "4.40"}
    assert len(objects) == 396
    assert len({obj.type_name for obj in objects}) == 23
    assert len({item.id for obj in objects for item in obj.properties}) == 98
    assert [len(obj.children or ()) for obj in objects if obj.type_name == "Group"] == [3]
