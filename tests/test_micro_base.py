"""Test the blank project that `devtools/micro_base.py` made from a file of EA1-PGM 4.51."""

from __future__ import annotations

import gzip
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import micro_base  # noqa: E402

from pycmore.ea9._container import MICRO, checksum, parse_container  # noqa: E402
from pycmore.ea9.micro import _BASES  # noqa: E402
from pycmore.live._jet import JetDatabase, powershell_path  # noqa: E402
from pycmore.tags import CLICK_KINDS, KINDS  # noqa: E402


def _read(click: str) -> bytes:
    return gzip.decompress((micro_base.FOLDER / _BASES[KINDS[click]]).read_bytes())


@pytest.fixture(scope="module")
def base() -> bytes:
    return _read("click serial")


def _changed(data: bytes, at: int, new: bytes) -> bytes:
    """Return *data* with *new* at byte *at* of the first section, and with the right checksum."""
    start = struct.unpack_from("<I", data)[0]
    out = bytearray(data)
    out[start + at : start + at + len(new)] = new
    struct.pack_into("<H", out, start + 30, checksum(out[start + 34 :]))
    return bytes(out)


@pytest.mark.parametrize("click", CLICK_KINDS)
def test_the_base_is_blank_and_names_nobody(click: str) -> None:
    micro_base.check_base(_read(click), click=click)


@pytest.mark.parametrize(("click", "other"), [("click serial", "click"), ("click", "click serial")])
def test_the_base_must_have_the_connection_that_the_caller_names(click: str, other: str) -> None:
    with pytest.raises(ValueError, match="lists of screens and protocols"):
        micro_base.check_base(_read(click), click=other)


def test_a_file_that_names_the_user_is_refused(base: bytes) -> None:
    folder = "C-more micro"
    with pytest.raises(ValueError, match="private texts"):
        micro_base.check_base(base, [folder])


@pytest.mark.parametrize(
    ("at", "new", "what"),
    [
        (10, b"\x28\x04", "version '4.40'"),
        (micro_base.PANEL_AT, b"\x10", "panel type 16"),
        (72, struct.pack("<4H", 1, 1, 1, 113), "lists of screens and protocols"),
    ],
)
def test_another_project_is_refused(base: bytes, at: int, new: bytes, what: str) -> None:
    with pytest.raises(ValueError, match=what):
        micro_base.check_base(_changed(base, at, new))


@pytest.mark.skipif(not powershell_path().is_file(), reason="Jet needs the 32-bit PowerShell.")
@pytest.mark.parametrize("click", CLICK_KINDS)
def test_the_base_has_a_click_and_only_system_tags(click: str, tmp_path: Path) -> None:
    section = parse_container(_read(click), MICRO).sections[6]
    assert section is not None
    path = tmp_path / "tags.mdb"
    path.write_bytes(section[48:])
    devices, tags = JetDatabase(path).query_many(
        ["SELECT DeviceID, DeviceName, Protocol FROM Device", "SELECT TagID FROM Tag"]
    )
    assert devices.rows == ((1, "<INTERNAL>", 0), (2, "DEV001", KINDS[click]))
    assert tags.rows == ((30001,), (30002,))
