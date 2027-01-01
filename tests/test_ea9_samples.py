"""Check `pycmore.ea9` against the sample projects that the installed EA9 V6 editor came with.

The samples belong to AutomationDirect, so they are not in the repository. The tests read them
from the editor's folder. They skip if it is missing, and fail instead if `PYCMORE_EA9=1`.
They run no program.
"""

from __future__ import annotations

import hashlib
import os
import struct
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

from pycmore.ea9._container import format_container, parse_container
from pycmore.ea9._convert import screen_from_record, screen_to_record
from pycmore.ea9._fonts import add_fonts
from pycmore.ea9._images import Picture, add_pictures, drawn_size, format_images, parse_images
from pycmore.ea9._object import StyledObject
from pycmore.ea9._records import ObjectRecord, ProjectRecord, format_project, parse_project
from pycmore.ea9._rect import Rect
from pycmore.ea9.kinds.trends import LineTrendGraph, TrendLine, TrendPoint
from pycmore.ea9.objects import RawObject
from pycmore.screens import read_ea9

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


def _pictures(project: ProjectRecord) -> dict[Picture, int]:
    """Return the number of each picture of *project*."""
    data = project.sections[_IMAGES]
    return {} if data is None else {i.picture(): i.number for i in parse_images(data).pictures}


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
@pytest.mark.parametrize("name", sorted(HASHES))
def test_read_ea9_reads_each_sample(folder: Path, name: str) -> None:
    """`sample_box_conveyor.eap9` has a recipe with a system tag, whose type the file does not have."""
    _sample(folder, name)
    project = read_ea9(folder / name)
    assert project.screens
    for screen in project.screens:
        for obj in screen.objects:
            assert isinstance(obj, StyledObject | RawObject)


@pytest.mark.parametrize("name", sorted(HASHES))
def test_the_screens_keep_every_property_through_the_dataclasses(folder: Path, name: str) -> None:
    project = parse_project(_sample(folder, name))
    first = project.sections[0]
    assert first is not None
    section, fonts = add_fonts(first, [])
    assert section == first
    pictures = _pictures(project)
    for record in project.screens:
        screen = screen_from_record(record, fonts=fonts, pictures=pictures)
        written = screen_to_record(screen, fonts=fonts, pictures=pictures)
        assert screen_from_record(written, fonts=fonts, pictures=pictures) == screen
        # The writer has its own order of the properties.
        assert [_without_order(obj) for obj in written.objects] == [
            _without_order(obj) for obj in record.objects
        ]


@pytest.mark.parametrize("name", sorted(HASHES))
def test_no_object_of_a_sample_has_a_setting_that_pycmore_calls_ignored(
    folder: Path, name: str
) -> None:
    project = parse_project(_sample(folder, name))
    first = project.sections[0]
    assert first is not None
    _, fonts = add_fonts(first, [])
    for record in project.screens:
        for obj in screen_from_record(record, fonts=fonts, pictures=_pictures(project)).objects:
            if isinstance(obj, StyledObject):
                assert list(obj.ignored_problems()) == []


def test_the_trend_that_the_ea9_editor_wrote(folder: Path) -> None:
    trends = []
    for name in HASHES:
        project = parse_project(_sample(folder, name))
        first = project.sections[0]
        assert first is not None
        _, fonts = add_fonts(first, [])
        tags = {"Seconds tag": 30031, "Minutes tag": 30030, "Hours tag": 30029}
        for record in project.screens:
            screen = screen_from_record(record, tags=tags, fonts=fonts, pictures=_pictures(project))
            trends += [obj for obj in screen.objects if isinstance(obj, LineTrendGraph)]
    (trend,) = trends
    assert trend.rect == Rect(244, 250, 537, 313)
    # Each name has a text for each language of the project.
    names = [name[0] for name in trend.line_names or () if isinstance(name, tuple)]
    assert names[:3] == ["Seconds", "Minutes", "Hours"]
    assert (trend.tags or ())[:3] == ("Seconds tag", "Minutes tag", "Hours tag")
    assert set(trend.line_styles or ()) == {TrendLine.THIN_SOLID}
    assert set(trend.point_styles or ()) == {TrendPoint.NONE}
    assert (trend.interval, trend.range.maximum) == (3, 60)
    # Its data type is unsigned, and `write_ea9` refuses that. It also writes a log.
    refused = {item.id for item in trend.extra if item.id in trend.REFUSED_EXTRA}
    assert refused == {0x267D, 0x14E3}


def _without_order(obj: ObjectRecord) -> tuple[object, ...]:
    properties = sorted(obj.properties, key=lambda item: item.id)
    return obj.type_name, obj.rect, properties, obj.children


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


# How many pictures each sample has, by the bits of a pixel. The other samples have none.
PICTURES = {
    "sample multi_source_recipe_address_book.eap9": {32: 1},
    "sample_ A-D K-Sequence.eap9": {24: 4, 8: 1},
    "sample_alarms_events.eap9": {24: 2, 8: 1},
    "sample_box_conveyor.eap9": {24: 8, 8: 2},
    "sample_language.eap9": {24: 1, 8: 4, 4: 2},
    "sample_single_source_recipe.eap9": {24: 4},
}
_IMAGES = 3  # The section with the pictures.
_BITS = 14  # The offset of the bits of a pixel in a picture.


@pytest.mark.parametrize("name", sorted(HASHES))
def test_the_pictures_rebuild(folder: Path, name: str) -> None:
    data = parse_container(_sample(folder, name)).sections[_IMAGES]
    assert data is not None
    section = parse_images(data)
    assert format_images(section) == data
    bits = Counter(item.dib[_BITS] for item in section.pictures)
    assert bits == PICTURES.get(name, {})


@pytest.mark.parametrize("name", sorted(PICTURES))
def test_pycmore_writes_a_24_bit_picture_as_the_editor_does(folder: Path, name: str) -> None:
    data = parse_container(_sample(folder, name)).sections[_IMAGES]
    assert data is not None
    stored = parse_images(data).pictures
    written, numbers = add_pictures(data, [item.picture() for item in stored])
    for item in stored:
        # A picture gets its own number again only if pycmore writes the same bytes for it.
        assert (numbers[item.picture()] == item.number) == (item.dib[_BITS] == 24)
    new = {item.number: item for item in parse_images(written).pictures}
    for item in stored:
        assert new[numbers[item.picture()]].picture() == item.picture()


@pytest.mark.parametrize("name", sorted(HASHES))
def test_each_object_refers_to_a_picture_of_its_project(folder: Path, name: str) -> None:
    project = parse_project(_sample(folder, name))
    data = project.sections[_IMAGES]
    assert data is not None
    named = {0xE194, 0x6192, 0x6193}  # BMPNAMEARRAY, ONBMPNAME and OFFBMPNAME.
    used = set()
    for screen in project.screens:
        for obj in _flat(screen.objects):
            for item in obj.properties:
                if item.id in named:
                    entries = item.value if isinstance(item.value, tuple) else ((0, item.value),)
                    used |= {text for _, text in entries}
    assert used == {item.name for item in parse_images(data).pictures}


@pytest.mark.parametrize("name", sorted(PICTURES))
def test_the_drawn_size_of_a_picture(folder: Path, name: str) -> None:
    project = parse_project(_sample(folder, name))
    data = project.sections[_IMAGES]
    assert data is not None
    pictures = {item.name: item.picture() for item in parse_images(data).pictures}
    checked = 0
    for screen in project.screens:
        for obj in _flat(screen.objects):
            if obj.type_name not in ("StaticBitmap", "AnimationBitmap"):
                continue
            values = {item.id: item.value for item in obj.properties}
            left, top, right, bottom = obj.rect
            shown = values[0xE194]
            assert isinstance(shown, tuple)
            size = drawn_size(
                pictures[str(shown[0][1])],
                right - left,
                bottom - top,
                stretch=values.get(0x92D5) == ((0, True),),
                keep_ratio=values.get(0x92D4) == ((0, True),),
            )
            assert size == (values[0x3458], values[0x3459]), obj.name
            checked += 1
    assert checked
