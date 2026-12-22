"""Tests of `pycmore.ea9.cmpv.convert_ea9` against a fake of C-more's windows.

`FakeConverter` shows the windows that a live run with a file from `write_ea9` showed.
tests/test_ea9_cmpv_live.py converts files with C-more.
"""

from __future__ import annotations

import dataclasses
import functools
import io
import sys
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import cmpv, project
from pycmore.ea9._container import parse_container
from pycmore.ea9.cmpv import Conversion, ConversionError, convert_ea9
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import write_ea9
from pycmore.live import _hidden
from pycmore.live._session import Settings
from tests.test_cmore_runner import FAST, MAIN, Dialogs, FakeCmore

SCREENS = (1, 7, 30)
OLD = b"the file that was there before"
ALL = "All objects have been converted from EA9 to CM5 Ver9."


def archive(*names: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as file:
        for name in names:
            file.writestr(name, b"encrypted")
    return buffer.getvalue()


GOOD = archive("EA_.mdb", *(f"Scr{number}.kescr" for number in SCREENS))


class FakeConverter(FakeCmore):
    """A C-more that converts a file from `write_ea9`, on a desktop with the package's rules."""

    allowed_commands = _hidden.Desktop.allowed_commands
    command = _hidden.Desktop.command
    conversion: Dialogs = (
        ("Project Conversion", (), {"OK": 1}),
        (MAIN, (ALL,), {"&No": 7, "&Yes": 6}),
    )
    saved = GOOD

    def __init__(self, **options: Any) -> None:
        super().__init__(older=True, **options)


@dataclasses.dataclass
class Bench:
    """The files of one test, and the C-mores that `convert_ea9` started."""

    source: Path
    target: Path
    exe: Path
    temp: Path
    started: list[FakeConverter] = dataclasses.field(default_factory=list)

    def convert(
        self,
        fake: FakeConverter | None = None,
        *,
        overwrite: bool = True,
        settings: Settings = FAST,
    ) -> Conversion:
        """Convert `source` to `target` with *fake* instead of C-more."""

        def desktop() -> FakeConverter:
            self.started.append(fake or FakeConverter())
            return self.started[-1]

        return cmpv._convert(
            self.source,
            self.target,
            overwrite=overwrite,
            exe=self.exe,
            settings=settings,
            desktop_factory=desktop,
        )

    def refused(self, fake: FakeConverter | None = None, **options: Any) -> ConversionError:
        """Convert, and return the error. Check that the conversion left nothing behind."""
        with pytest.raises(ConversionError) as caught:
            self.convert(fake, **options)
        self.check_untouched()
        return caught.value

    def check_untouched(self) -> None:
        """Check that the target is the old file, that nothing is next to it, and that C-more has
        ended."""
        assert self.target.read_bytes() == OLD
        assert [path.name for path in self.target.parent.iterdir()] == [self.target.name]
        self.check_ended()

    def check_ended(self) -> None:
        assert all(fake.shutdowns == 1 for fake in self.started)
        # Only pictures stay in the temp folder.
        assert {path.suffix for path in self.temp.iterdir()} <= {".png"}


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bench:
    folders = [tmp_path / name for name in ("source", "target", "exe", "temp")]
    for folder in folders:
        folder.mkdir()
    source, target, exe, temp = folders
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    write_ea9(source / "station.eap9", [Screen(n, f"Screen {n}") for n in SCREENS], [])
    (target / "station.cmpv").write_bytes(OLD)
    (exe / "EA-PGM.exe").write_bytes(b"")
    return Bench(source / "station.eap9", target / "station.cmpv", exe / "EA-PGM.exe", temp)


# ---------------------------------------------------------------- a conversion


def test_it_converts_a_file(bench: Bench) -> None:
    before = bench.source.read_bytes()
    bench.target.unlink()
    result = bench.convert(overwrite=False)
    assert (result.path, result.screens, result.version) == (bench.target, SCREENS, "9.3.0.111")
    assert bench.target.read_bytes() == GOOD
    assert bench.source.read_bytes() == before
    assert list(bench.target.parent.iterdir()) == [bench.target]
    bench.check_ended()
    assert not list(bench.temp.iterdir())


def test_it_sends_only_the_expected_commands_and_presses(bench: Bench) -> None:
    fake = FakeConverter(whats_new=True)
    bench.convert(fake)
    assert fake.events == [
        "What's New: Close",
        "Start a Project : Version 9.03 : Cancel",
        "command Open Project",
        "Open: &Open",
        "open screens.eap9",
        f"{MAIN}: OK",
        "Project Conversion: OK",
        f"{MAIN}: &No",
        "command Save Project As",
        "Save As: &Save",
        "save as screens.cmpv",
        "command Close Project",
        "closed",
    ]


def test_it_answers_no_if_c_more_asks_to_save_the_changes(bench: Bench) -> None:
    class Modified(FakeConverter):
        def _close_project(self) -> None:
            self.modified = True
            super()._close_project()

    fake = Modified()
    bench.convert(fake)
    assert fake.events[-2:] == [f"{MAIN}: &No", "closed"]


def test_overwrite_replaces_the_file(bench: Bench) -> None:
    bench.convert()
    assert bench.target.read_bytes() == GOOD


def test_it_converts_without_the_start_dialog(bench: Bench) -> None:
    fake = FakeConverter(start_dialog=False)
    bench.convert(fake, settings=dataclasses.replace(FAST, no_dialog=0.02))
    assert bench.target.read_bytes() == GOOD


def test_it_gives_c_more_a_copy(bench: Bench) -> None:
    fake = FakeConverter()
    bench.convert(fake)
    opened, saved = (Path(text) for _, text in fake.texts)
    assert (opened.name, saved.name) == ("screens.eap9", "screens.cmpv")
    assert opened.parent == saved.parent
    assert opened.parent.parent == bench.temp.resolve()


# ---------------------------------------------------------------- refusals before the start


def test_it_refuses_an_existing_target_without_overwrite(bench: Bench) -> None:
    error = bench.refused(overwrite=False)
    assert error.code == "target_exists"
    assert "Pass overwrite=True" in str(error)
    assert bench.started == []


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("station.eap9", "does not end in .cmpv"),
        ("missing/station.cmpv", "There is no folder"),
        ("folder.cmpv", "is a folder"),
    ],
)
def test_it_refuses_a_target_that_cannot_be_a_file(bench: Bench, name: str, why: str) -> None:
    folder = bench.temp.parent / "folder.cmpv"
    folder.mkdir()
    old, bench.target = bench.target, bench.temp.parent / name
    with pytest.raises(ConversionError, match=why) as caught:
        bench.convert()
    assert caught.value.code == "target"
    assert (bench.started, old.read_bytes()) == ([], OLD)


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda data: b"PK" + data, id="another format"),
        pytest.param(lambda data: b"", id="empty"),
        pytest.param(lambda data: data[:-1] + b"\x55", id="damaged"),
    ],
)
def test_it_refuses_a_source_that_write_ea9_did_not_write(
    bench: Bench, change: Callable[[bytes], bytes]
) -> None:
    changed = change(bench.source.read_bytes())
    assert changed != bench.source.read_bytes()
    bench.source.write_bytes(changed)
    error = bench.refused()
    assert (error.code, bench.started) == ("source", [])
    assert "is not a file from write_ea9" in str(error)


def test_it_refuses_a_6_80_file(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    container = parse_container(bench.source.read_bytes())
    first = container.sections[0]
    assert first is not None
    first = first[:10] + b"\x50\x06" + first[12:]
    sections = (first, *container.sections[1:])
    monkeypatch.setattr(
        cmpv, "parse_container", lambda data: dataclasses.replace(container, sections=sections)
    )
    error = bench.refused()
    assert (error.code, bench.started) == ("source", [])
    assert "it is a file of version 6.80" in str(error)


def test_it_refuses_a_source_that_is_missing(bench: Bench) -> None:
    bench.source.unlink()
    error = bench.refused()
    assert (error.code, bench.started) == ("source", [])


def test_it_refuses_a_missing_c_more(bench: Bench) -> None:
    bench.exe.unlink()
    error = bench.refused()
    assert (error.code, bench.started) == ("no_cmore", [])


@pytest.mark.parametrize("version", [(6, 80, 0, 0), None])
def test_it_refuses_another_version_and_starts_nothing(
    bench: Bench, version: tuple[int, int, int, int] | None
) -> None:
    fake = FakeConverter()
    fake.version = version
    error = bench.refused(fake)
    assert error.code == "version"
    assert fake.started == []


@pytest.mark.parametrize("timeout", [0, -1, float("nan")])
def test_it_refuses_a_timeout_that_is_not_positive(bench: Bench, timeout: float) -> None:
    with pytest.raises(ValueError, match="more than 0"):
        convert_ea9(bench.source, bench.target, timeout=timeout)


def test_it_refuses_another_system(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(sys, "platform", "linux")
        with pytest.raises(ConversionError) as caught:
            convert_ea9(bench.source, bench.target, overwrite=True)
    assert caught.value.code == "platform"
    bench.check_untouched()


@pytest.mark.skipif(sys.platform != "win32", reason="convert_ea9 runs only on Windows")
def test_the_public_function_passes_its_arguments_on(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Any, ...]] = []

    def convert(source: Path, target: Path, **options: Any) -> None:
        calls.append((source, target, options))

    monkeypatch.setattr(cmpv, "_convert", convert)
    convert_ea9(str(bench.source), str(bench.target), exe=str(bench.exe), timeout=7)
    convert_ea9(bench.source, bench.target, overwrite=True)
    first, second = calls
    assert first[:2] == second[:2] == (bench.source, bench.target)
    assert first[2] == {
        "overwrite": False,
        "exe": bench.exe,
        "settings": cmpv.Settings(timeout=7),
        "desktop_factory": _hidden.Win32Desktop,
    }
    assert (second[2]["overwrite"], second[2]["exe"]) == (True, _hidden.EA_PGM)
    assert second[2]["settings"].timeout == 120


# ---------------------------------------------------------------- windows of C-more


def add_dialog(fake: FakeConverter, count: int, *dialog: Any) -> None:
    """Let *fake* show *dialog* after the first *count* dialogs of the conversion."""
    fake.conversion = (*fake.conversion[:count], dialog, *fake.conversion[count:])


@pytest.mark.parametrize(
    ("dialog", "code", "text"),
    [
        (
            ("EA9 to CM5 Ver9 Conversion Results", ("A list",), {"OK": 1}),
            "objects_changed",
            "a list of the objects that it changed or left out",
        ),
        (("Panel Resolution Difference", (), {"OK": 1}), "panel", "Write the .eap9 file again"),
        (
            (MAIN, ("Error GUI-125 : This file is damaged.",), {"OK": 2}),
            "cmore_error",
            "C-more reported: Error GUI-125 : This file is damaged.",
        ),
        (
            ("License", ("Expired",), {"OK": 1}),
            "unknown_window",
            "does not know: 'License'. Its text is: 'Expired",
        ),
    ],
)
@pytest.mark.parametrize("count", [0, 1, 2])
def test_it_stops_at_a_window_that_it_does_not_answer(
    bench: Bench, dialog: tuple[Any, ...], code: str, text: str, count: int
) -> None:
    fake = FakeConverter()
    add_dialog(fake, count, *dialog)
    error = bench.refused(fake)
    assert error.code == code
    assert text in str(error)
    assert "station.cmpv is as it was." in str(error)
    assert error.picture is not None and error.picture.read_bytes() == b"png"
    assert str(error.picture) in str(error)
    assert error.picture.parent == bench.temp
    # The window is still up, so nothing pressed its button.
    assert dialog[0] in [window.title for window in fake.shown.values()]
    assert "command Save Project As" not in fake.events


def test_the_picture_shows_the_window_that_stopped_the_conversion(bench: Bench) -> None:
    pictures: list[int] = []

    class Camera(FakeConverter):
        def screenshot(self, hwnd: int, path: Path) -> bool:
            pictures.append(hwnd)
            return super().screenshot(hwnd, path)

    fake = Camera()
    add_dialog(fake, 1, "License", (), {"OK": 1})
    bench.refused(fake)
    assert [fake.shown[hwnd].title for hwnd in pictures] == ["License"]


def test_an_error_without_a_picture(bench: Bench) -> None:
    class Blind(FakeConverter):
        def screenshot(self, hwnd: int, path: Path) -> bool:
            return False

    fake = Blind()
    add_dialog(fake, 1, "License", (), {"OK": 1})
    error = bench.refused(fake)
    assert (error.code, error.picture) == ("unknown_window", None)
    assert "The picture" not in str(error)


def test_it_stops_at_an_unknown_window_during_the_save(bench: Bench) -> None:
    class Full(FakeConverter):
        def _save_as_dialog(self) -> None:
            self.show(MAIN, texts=("The disk is full.",), buttons={"OK": (2, None)})

    fake = Full()
    error = bench.refused(fake)
    assert error.code == "unknown_window"
    assert "The disk is full." in str(error)


def test_it_stops_if_c_more_does_not_report_all_objects(bench: Bench) -> None:
    class Silent(FakeConverter):
        conversion = FakeConverter.conversion[:1]

    fake = Silent()
    error = bench.refused(fake)
    assert error.code == "not_reported"
    assert "command Save Project As" not in fake.events


def test_it_stops_if_a_step_takes_too_long(bench: Bench) -> None:
    fake = FakeConverter(hooks={"opened": lambda fake: fake.show("Project Reading") and None})
    error = bench.refused(fake, settings=dataclasses.replace(FAST, timeout=0.1))
    assert error.code == "timeout"
    assert "'open' did not finish within 0.1 s" in str(error)
    assert "Try again with a longer timeout." in str(error)
    assert error.picture is not None


def test_it_stops_if_c_more_ends(bench: Bench) -> None:
    error = bench.refused(FakeConverter(hooks={"opened": lambda fake: setattr(fake, "dead", True)}))
    assert (error.code, error.picture) == ("cmore_ended", None)


def test_it_stops_if_a_call_hangs(bench: Bench) -> None:
    def hang(fake: FakeCmore) -> None:
        fake.dead = True  # Win32Desktop ends C-more before it raises.
        raise _hidden.DesktopError("EA-PGM did not answer windows within 60.0 s.")

    error = bench.refused(FakeConverter(hooks={"opened": hang}))
    assert error.code == "failed"
    assert "did not answer windows" in str(error)


def test_it_stops_if_c_more_is_not_isolated(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_hidden, "_ISOLATION_TIMEOUT", 0.0)
    fake = FakeConverter()
    fake.isolated = False
    error = bench.refused(fake)
    assert error.code == "failed"
    assert fake.events == []


# ---------------------------------------------------------------- the saved file


@pytest.mark.parametrize(
    ("saved", "text"),
    [
        (archive("EA_.mdb", "Scr1.kescr", "Scr30.kescr"), "without these screens: 7."),
        (archive("EA_.mdb"), "without these screens: 1, 7, 30."),
        (archive("Scr1.kescr", "xScr7.kescr", "Scr7.kescr.bak", "Scr30.kescr"), "screens: 7."),
        (GOOD[:-10], "not a .cmpv"),
        (b"", "not a .cmpv"),
    ],
)
def test_it_stops_if_the_saved_file_does_not_have_every_screen(
    bench: Bench, saved: bytes, text: str
) -> None:
    fake = FakeConverter()
    fake.saved = saved
    error = bench.refused(fake)
    assert error.code == "screens_missing"
    assert text in str(error)


def test_it_stops_if_the_cleanup_fails(bench: Bench) -> None:
    fake = FakeConverter()
    fake.shutdown_error = _hidden.DesktopError("These processes still ran: pid 11 (EA-PGM.exe).")
    with pytest.raises(ConversionError) as caught:
        bench.convert(fake)
    assert caught.value.code == "failed"
    assert "pid 11 (EA-PGM.exe)" in str(caught.value)
    assert bench.target.read_bytes() == OLD


def test_the_message_has_a_failed_cleanup_after_another_error(bench: Bench) -> None:
    fake = FakeConverter()
    add_dialog(fake, 1, "License", (), {"OK": 1})
    fake.shutdown_error = _hidden.DesktopError("These processes still ran: pid 11 (EA-PGM.exe).")
    with pytest.raises(ConversionError) as caught:
        bench.convert(fake)
    assert caught.value.code == "unknown_window"
    assert "pid 11 (EA-PGM.exe)" in str(caught.value)


# ---------------------------------------------------------------- the target


def test_it_does_not_replace_a_target_that_appears_during_the_conversion(bench: Bench) -> None:
    bench.target.unlink()
    fake = FakeConverter(hooks={"closed": lambda fake: bench.target.write_bytes(OLD) and None})
    error = bench.refused(fake, overwrite=False)
    assert error.code == "target_exists"


@pytest.mark.skipif(sys.platform != "win32", reason="On Linux, os.rename replaces a file")
def test_it_does_not_replace_a_target_that_appears_in_the_last_step(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench.target.unlink()
    rename = project.os.rename

    def late(source: Path, target: Path) -> None:
        target.write_bytes(OLD)
        rename(source, target)

    monkeypatch.setattr(project.os, "rename", late)
    assert bench.refused(overwrite=False).code == "target_exists"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows locks an open file")
def test_it_keeps_a_target_that_another_program_has_open(bench: Bench) -> None:
    with bench.target.open("rb"):
        error = bench.refused()
    assert error.code == "target_not_written"
    assert "station.cmpv is as it was." in str(error)


def test_it_keeps_a_target_that_is_read_only_and_starts_nothing(bench: Bench) -> None:
    bench.target.chmod(0o444)
    try:
        if sys.platform != "win32":
            pytest.skip("Linux can replace a file that is read-only")
        error = bench.refused()
    finally:
        bench.target.chmod(0o644)
    assert (error.code, bench.started) == ("target_not_written", [])


@pytest.mark.parametrize("step", ["write", "replace"])
@pytest.mark.parametrize("error", [PermissionError(13, "Permission denied"), KeyboardInterrupt()])
def test_it_leaves_nothing_if_the_last_step_fails(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, step: str, error: BaseException
) -> None:
    write = Path.write_bytes

    def fail(*args: Any) -> Any:
        if step == "write":
            if args[0].parent != bench.target.parent:
                return write(*args)
            write(args[0], args[1][:5])  # A part of the file is there already.
        raise error

    if step == "write":
        monkeypatch.setattr(Path, "write_bytes", fail)
    else:
        monkeypatch.setattr(project.os, "replace", fail)
    with pytest.raises((ConversionError, KeyboardInterrupt)) as caught:
        bench.convert()
    assert isinstance(caught.value, KeyboardInterrupt) or caught.value.code == "target_not_written"
    bench.check_untouched()


# ---------------------------------------------------------------- a fault at every call

CALLS = (
    "_launch",
    "_post_command",
    "_send_click",
    "_set_text",
    "accessible",
    "alive",
    "cmore_processes",
    "controls",
    "file_version",
    "launched",
    "read_text",
    "window_pid",
    "windows",
)


class Faulty(FakeConverter):
    """A FakeConverter that runs *fault* at the start of its call number *at* of `CALLS`."""

    def __init__(self, at: int, fault: Callable[[FakeConverter], None]) -> None:
        super().__init__()
        self.at = at
        self.fault = fault
        self.calls = 0
        for name in CALLS:
            setattr(self, name, functools.partial(self.call, getattr(self, name)))

    def call(self, method: Callable[..., Any], *args: Any) -> Any:
        self.calls += 1
        if self.calls == self.at:
            self.fault(self)
        return method(*args)


def interrupt(fake: FakeConverter) -> None:
    raise KeyboardInterrupt


def end(fake: FakeConverter) -> None:
    fake.dead = True


def fail(fake: FakeConverter) -> None:
    raise _hidden.DesktopError("EA-PGM did not answer.")


@pytest.mark.parametrize("fault", [interrupt, end, fail])
def test_a_fault_at_any_call_leaves_the_target_and_no_c_more(
    bench: Bench, fault: Callable[[FakeConverter], None]
) -> None:
    clean = Faulty(0, fault)
    bench.convert(clean)
    total = clean.calls
    assert total > 50
    settings = dataclasses.replace(FAST, timeout=0.2)
    converted = []
    for at in range(1, total + 1):
        bench.target.write_bytes(OLD)
        try:
            bench.convert(Faulty(at, fault), settings=settings)
        except (ConversionError, KeyboardInterrupt) as error:
            assert isinstance(error, KeyboardInterrupt) == (fault is interrupt)
            bench.check_untouched()
        else:
            # C-more had saved and closed the project before the fault.
            converted.append(at)
            assert bench.target.read_bytes() == GOOD
            bench.check_ended()
    assert fault is not interrupt or converted == []
    assert all(at > total - 10 for at in converted), (converted, total)
