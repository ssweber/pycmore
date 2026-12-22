"""Check `pycmore.ea9` against the sample projects that the installed EA9 V6 editor came with.

The samples belong to AutomationDirect, so they are not in the repository. The tests read them
from the editor's folder. They skip if it is missing, and fail instead if `PYCMORE_EA9=1`.
They run no program.
"""

from __future__ import annotations

import hashlib
import os
import struct
from collections.abc import Iterator
from pathlib import Path

import pytest

from pycmore.ea9._container import format_container, parse_container
from pycmore.ea9._convert import screen_from_record, screen_to_record
from pycmore.ea9._fonts import add_fonts
from pycmore.ea9._records import ObjectRecord, format_project, parse_project

SAMPLES = Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project")
HASHES: dict[str, str] = {
    "Managing Logging Devices.eap9": "4375a5c27633826a92ea4a1f3c3d864ca18f8aab7feaa11a9df80581dad93a16",
    "sample multi_source_recipe_address_book.eap9": "2ca819d2653a2e327cd6f8dbd4de6a472b0146e67dcbea89991a2d15df3c785d",
    "sample_ A-D K-Sequence.eap9": "f35cb9424295406b31094c3bcd0a5f6695a90baf086bcf7ad1def6807f35ee09",
    "sample_alarms_events.eap9": "ebf2563db4a30e7abbedf5f75818adb963962a1827ae01cfb385f49da3dd0549",
    "sample_box_conveyor.eap9": "6a2d056bebdefd95442f3962efa92839b2d118f885f6435d62204e187b6df070",
    "sample_keybutton 6 inch panel.eap9": "c929e969a79b7895112afc7abcc6c357f31a5c0392c2ccaa01afc31202c3fcac",
    "sample_language.eap9": "652f7cfa7da2b952f4c52e749b70d6b5e2775651af4ec78213499d8f321b64cb",
    "sample_single_source_recipe.eap9": "7ce624337c57223913d133f8090dd8f42e45cdc8f63fe385869be7d0d46d3576",
    "sample_USER_LED.eap9": "6109ca66747050fa0ad64d1944ef0adb455b60edb269ac80a40c2481f265fb81",
}


@pytest.fixture(scope="module")
def folder() -> Path:
    if not SAMPLES.is_dir():
        message = f"The samples of the EA9 editor are not at {SAMPLES}."
        if os.environ.get("PYCMORE_EA9") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return SAMPLES


def _sample(folder: Path, name: str) -> bytes:
    data = (folder / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == HASHES[name], f"{name} is not the known sample."
    return data


def _boundaries(data: bytes) -> list[int]:
    """Return the offset where each part of a 6.52 file starts, and where the last one ends."""
    screens = struct.unpack_from("<H", data, 88)[0]
    pairs = [struct.unpack_from("<II", data, 8 * i) for i in range(11)]
    pairs += [struct.unpack_from("<II", data, 90 + 8 * i) for i in range(screens)]
    used = [(offset, size) for offset, size in pairs if offset]
    return sorted({offset for offset, _ in used} | {offset + size for offset, size in used})


@pytest.mark.parametrize("name", sorted(HASHES))
def test_the_container_rebuilds(folder: Path, name: str) -> None:
    data = _sample(folder, name)
    assert format_container(parse_container(data)) == data


@pytest.mark.parametrize("name", sorted(HASHES))
def test_a_cut_at_each_part_boundary_is_refused(folder: Path, name: str) -> None:
    data = _sample(folder, name)
    for end in _boundaries(data):
        for size in (end - 1, end, end + 1):
            if size < len(data):
                with pytest.raises(ValueError):
                    parse_container(data[:size])


def _flat(objects: tuple[ObjectRecord, ...]) -> Iterator[ObjectRecord]:
    for obj in objects:
        yield obj
        yield from _flat(obj.children or ())


@pytest.mark.parametrize("name", sorted(HASHES))
def test_the_records_rebuild(folder: Path, name: str) -> None:
    data = _sample(folder, name)
    assert format_project(parse_project(data)) == data


@pytest.mark.parametrize("name", sorted(HASHES))
def test_the_screens_keep_every_property_through_the_dataclasses(folder: Path, name: str) -> None:
    project = parse_project(_sample(folder, name))
    first = project.sections[0]
    assert first is not None
    section, fonts = add_fonts(first, [])
    assert section == first
    for record in project.screens:
        screen = screen_from_record(record, fonts=fonts)
        written = screen_to_record(screen, fonts=fonts)
        assert screen_from_record(written, fonts=fonts) == screen
        # The writer has its own order of the properties.
        assert [_without_order(obj) for obj in written.objects] == [
            _without_order(obj) for obj in record.objects
        ]


def _without_order(obj: ObjectRecord) -> tuple[object, ...]:
    properties = sorted(obj.properties, key=lambda item: item.id)
    return obj.type_name, obj.rect, properties, obj.tail, obj.children


def test_the_totals_of_the_nine_samples(folder: Path) -> None:
    objects: list[ObjectRecord] = []
    for name in HASHES:
        for screen in parse_project(_sample(folder, name)).screens:
            objects.extend(_flat(screen.objects))
    ids = {item.id for obj in objects for item in obj.properties}
    assert len(HASHES) == 9
    assert len(objects) == 342
    assert len({obj.type_name for obj in objects}) == 27
    assert len(ids) == 149
