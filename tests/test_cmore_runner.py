"""Tests of devtools/cmore_runner.py.

The unit tests run the runner against ``FakeCmore``, a model of the EA-PGM windows that live
runs showed. The tests marked ``cmore`` drive EA-PGM 9.03 and run only with PYCMORE_LIVE=1.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import os
import re
import subprocess
import sys
import types
import typing
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tests.test_cmore_desktop import FakeDesktop

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402

from pycmore.live import _hidden, _session  # noqa: E402

MAIN = cr.MAIN_TITLE
FAST = cr.Settings(
    timeout=2.0, grace=0.0, poll=0.001, press_timeout=0.1, after_close=0.0, crash_wait=0.0
)
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "cmore" / "v9.03"
BASE_T4W = FIXTURES / "base" / "base_T4W.cmpv"


# Dialogs that follow each other: the title, the texts, and the id of each button by its text.
Dialogs = tuple[tuple[str, tuple[str, ...], dict[str, int]], ...]


class FakeCmore(FakeDesktop):
    """A model of EA-PGM's windows from startup to Close Project.

    It shows "Start a Project" at launch, unless *start_dialog* is False. The Open and Save As
    dialogs open, save and close as EA-PGM's do. If *older* is set, the project goes through the
    four conversion prompts and is modified afterwards, so Close Project asks whether to save it.
    *hooks* maps an event name ("opened", "older", "closed") to a function that runs at that
    event.

    A subclass can replace *conversion*, the dialogs that follow the version prompt, and
    *saved*, the bytes that Save As writes. The first button of a dialog opens the next one.
    """

    conversion: Dialogs = (
        ("Project Conversion", (), {"OK": 1}),
        ("Panel Resolution Difference", (), {"OK": 1}),
        ("EA9 to CM5 Ver9 Conversion Results", (), {"OK": 1}),
    )
    saved = b"saved by the fake"

    def __init__(
        self,
        *,
        older: bool = False,
        whats_new: bool = False,
        start_dialog: bool = True,
        hooks: dict[str, Callable[[FakeCmore], None]] | None = None,
    ) -> None:
        super().__init__()
        self.older = older
        self.whats_new = whats_new
        self.start_dialog = start_dialog
        self.hooks = hooks or {}
        self.numbers = itertools.count(0x100)
        self.shown: dict[int, cd.Window] = {}
        self.kids: dict[int, list[cd.Control]] = {}
        self.actions: dict[int, Callable[[], None]] = {}
        self.text_of: dict[int, str] = {}
        self.events: list[str] = []
        self.modified = False
        self.dead = False
        self.main = 0
        self.windows_calls = 0

    # ---------------------------------------------------------------- the model

    def show(
        self,
        title: str,
        *,
        cls: str = "#32770",
        buttons: dict[str, tuple[int, Callable[[], None] | None]] | None = None,
        texts: tuple[str, ...] = (),
        edit_id: int | None = None,
        enabled: bool = True,
    ) -> int:
        hwnd = next(self.numbers)
        self.shown[hwnd] = cd.Window(
            hwnd=hwnd, cls=cls, title=title, owner=self.main, enabled=enabled, rect=(0, 0, 9, 9)
        )
        kids: list[cd.Control] = []
        for text in texts:
            kids.append(self._control(hwnd, "Static", 65535, text))
        if edit_id is not None:
            edit = self._control(hwnd, "Edit", edit_id, "")
            kids.append(edit)
        for text, (control_id, action) in (buttons or {}).items():
            button = self._control(hwnd, "Button", control_id, text)
            kids.append(button)
            self.actions[button.hwnd] = self._closer(hwnd, text, action)
        self.kids[hwnd] = kids
        return hwnd

    def _control(self, parent: int, cls: str, control_id: int, text: str) -> cd.Control:
        hwnd = next(self.numbers)
        self.text_of[hwnd] = text
        return cd.Control(
            hwnd=hwnd,
            parent=parent,
            cls=cls,
            id=control_id,
            text=text,
            visible=True,
            enabled=True,
            rect=(0, 0, 1, 1),
        )

    def _closer(
        self, hwnd: int, text: str, action: Callable[[], None] | None
    ) -> Callable[[], None]:
        def close() -> None:
            title = self.shown[hwnd].title
            del self.shown[hwnd]
            self.events.append(f"{title}: {text}")
            if action is not None:
                action()

        return close

    def edit_text(self, hwnd: int) -> str:
        [edit] = [c for c in self.kids[hwnd] if c.cls == "Edit"]
        return self.text_of[edit.hwnd]

    def set_main(self, title: str, enabled: bool = True) -> None:
        self.shown[self.main] = dataclasses.replace(
            self.shown[self.main], title=title, enabled=enabled
        )

    def hook(self, name: str) -> None:
        if name in self.hooks:
            self.hooks[name](self)

    def _project_open(self, path: Path) -> None:
        self.set_main(f"{MAIN} - [{path.name} - #1 Screen 1]")
        self.hook("opened")

    def _open_dialog(self) -> None:
        dialog = 0

        def opened() -> None:
            path = Path(self.edit_text(dialog))
            self.events.append(f"open {path.name}")
            if not self.older:
                self._project_open(path)
                return
            self.modified = True
            self.hook("older")

            def step(index: int) -> None:
                if index == len(self.conversion):
                    self._project_open(path)
                    return
                title, texts, buttons = self.conversion[index]
                first, *others = buttons.items()
                actions: dict[str, tuple[int, Callable[[], None] | None]] = {
                    first[0]: (first[1], lambda: step(index + 1))
                }
                actions |= {text: (control_id, None) for text, control_id in others}
                self.show(title, texts=texts, buttons=actions)

            self.show(
                MAIN,
                texts=("This project was created with an older version (Ver6.52).",),
                buttons={"OK": (1, lambda: step(0)), "Cancel": (2, None)},
            )

        dialog = self.show(
            "Open", edit_id=1148, buttons={"&Open": (1, opened), "Cancel": (2, None)}
        )

    def _save_as_dialog(self) -> None:
        dialog = 0

        def saved() -> None:
            path = Path(self.edit_text(dialog))
            path.write_bytes(self.saved)
            self.modified = False
            self.events.append(f"save as {path.name}")
            self.set_main(f"{MAIN} - [{path.name} - #1 Screen 1]")

        dialog = self.show(
            "Save As", edit_id=1001, buttons={"&Save": (1, saved), "Cancel": (2, None)}
        )

    def _close_project(self) -> None:
        def closed() -> None:
            self.events.append("closed")
            self.set_main(MAIN)
            self.hook("closed")

        if not self.modified:
            closed()
            return
        self.show(
            MAIN,
            texts=("Save changes to the project?",),
            buttons={"&Yes": (6, None), "&No": (7, closed), "Cancel": (2, None)},
        )

    # ---------------------------------------------------------------- Desktop

    def _launch(self, exe: Path, temp: Path) -> int:
        super()._launch(exe, temp)
        self.main = next(self.numbers)
        self.shown[self.main] = cd.Window(
            hwnd=self.main,
            cls="Afx:006E0000:8",
            title=MAIN,
            owner=0,
            enabled=False,
            rect=(0, 0, 9, 9),
        )
        if self.whats_new:
            self.show("What's New", cls="WebView2Host", buttons={"Close": (1, None)})
        if self.start_dialog:
            self.show_start_dialog()
        else:
            self.set_main(MAIN)
        return 4242

    def show_start_dialog(self) -> None:
        self.set_main(MAIN, enabled=False)
        self.show(
            "Start a Project : Version 9.03 ",
            buttons={"OK": (1, None), "Cancel": (2, lambda: self.set_main(MAIN))},
        )

    def _post_command(self, hwnd: int, command_id: int) -> None:
        self.commands.append((hwnd, command_id))
        self.events.append(f"command {cd.ALLOWED_COMMANDS[command_id]}")
        if command_id == cd.OPEN_PROJECT and any(
            w.title.startswith("Start a Project") for w in self.shown.values()
        ):
            # EA-PGM would open the project, but its Property List would stay empty.
            raise AssertionError("The runner sent Open Project while Start a Project was up.")
        {
            cd.OPEN_PROJECT: self._open_dialog,
            cd.SAVE_PROJECT_AS: self._save_as_dialog,
            cd.CLOSE_PROJECT: self._close_project,
        }[command_id]()

    def _send_click(self, hwnd: int, timeout: float) -> bool:
        self.clicks.append(hwnd)
        self.actions[hwnd]()
        return True

    def alive(self, pid: int) -> bool:
        return not self.dead and super().alive(pid)

    def all_ended(self) -> bool:
        return self.dead or super().all_ended()

    def windows(self, pid: int) -> list[cd.Window]:
        self.windows_calls += 1
        self.hook("poll")
        return list(self.shown.values())

    def controls(self, hwnd: int) -> list[cd.Control]:
        return [dataclasses.replace(c, text=self.text_of[c.hwnd]) for c in self.kids.get(hwnd, [])]

    def read_text(self, hwnd: int) -> str | None:
        return self.text_of.get(hwnd)

    def _set_text(self, hwnd: int, text: str) -> bool:
        self.texts.append((hwnd, text))
        self.text_of[hwnd] = text
        return True

    def accessible(self, hwnd: int) -> cd.Accessible | None:
        for kids in self.kids.values():
            for control in kids:
                if control.hwnd == hwnd and control.cls == "Button":
                    return cd.Accessible(name=control.text.replace("&", ""), role=43, state=0)
        return None


def run(
    tmp_path: Path,
    fake: FakeCmore,
    project: Path | None = None,
    *,
    save_as: str | None = None,
    record: bool = False,
    settings: cr.Settings = FAST,
) -> tuple[dict, Path]:
    if project is None:
        project = tmp_path / "source" / "base_T4W.cmpv"
        project.parent.mkdir(exist_ok=True)
        project.write_bytes(b"the base project")
    out = tmp_path / "out"
    result = cr.open_project(
        project,
        out,
        save_as=save_as,
        record=record,
        settings=settings,
        lock_path=tmp_path / "cmore.lock",
        exe=Path("EA-PGM.exe"),
        desktop_factory=lambda: fake,
    )
    return result, out


def prompts(result: dict) -> list[str]:
    return [a["prompt"] for a in result["answered"]]


# ---------------------------------------------------------------- the open command


def test_open_copies_opens_saves_as_and_closes(tmp_path: Path) -> None:
    fake = FakeCmore()
    result, out = run(tmp_path, fake, save_as="saved.cmpv")
    assert result["status"] == "ok", result["error"]
    assert fake.events == [
        "Start a Project : Version 9.03 : Cancel",
        "command Open Project",
        "Open: &Open",
        "open base_T4W.cmpv",
        "command Save Project As",
        "Save As: &Save",
        "save as saved.cmpv",
        "command Close Project",
        "closed",
    ]
    assert (out / "base_T4W.cmpv").read_bytes() == b"the base project"
    assert (out / "saved.cmpv").read_bytes() == b"saved by the fake"
    assert fake.shutdowns == 1
    assert not (tmp_path / "cmore.lock").exists()


@pytest.mark.parametrize("running", [[], [99]])
def test_open_records_whether_another_ea_pgm_ran(tmp_path: Path, running: list[int]) -> None:
    fake = FakeCmore()
    fake.running = running
    result, out = run(tmp_path, fake)
    assert result["status"] == "ok", result["error"]
    assert result["other_ea_pgm"] is bool(running)
    saved = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert saved["other_ea_pgm"] is bool(running)


@pytest.mark.parametrize("running", [[], [99]])
def test_open_fails_and_sends_nothing_if_ea_pgm_is_not_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, running: list[int]
) -> None:
    monkeypatch.setattr(_hidden, "_ISOLATION_TIMEOUT", 0.0)
    fake = FakeCmore()
    fake.running = running
    fake.isolated = False
    result, _ = run(tmp_path, fake)
    assert result["status"] == "failed"
    assert result["error"].startswith("IsolationError")
    assert result["other_ea_pgm"] is bool(running)
    assert fake.events == []


def test_open_records_null_if_the_lock_is_held(tmp_path: Path) -> None:
    (tmp_path / "cmore.lock").write_text("other run\n", encoding="utf-8")
    result, _ = run(tmp_path, FakeCmore())
    assert result["error"].startswith("LockHeldError")
    assert result["other_ea_pgm"] is None


def test_open_types_the_full_path_of_the_copy(tmp_path: Path) -> None:
    fake = FakeCmore()
    result, out = run(tmp_path, fake, save_as="saved.cmpv")
    assert result["status"] == "ok", result["error"]
    assert [text for _, text in fake.texts] == [
        str(out.resolve() / "base_T4W.cmpv"),
        str(out.resolve() / "saved.cmpv"),
    ]


def test_open_cancels_start_a_project_before_open_project(tmp_path: Path) -> None:
    fake = FakeCmore()
    result, _ = run(tmp_path, fake)
    assert result["status"] == "ok", result["error"]
    assert fake.events.index("Start a Project : Version 9.03 : Cancel") < fake.events.index(
        "command Open Project"
    )


@pytest.mark.parametrize(("page", "status"), [({"Close"}, "ok"), (set(), "failed")])
def test_open_closes_start_a_project_on_the_page_read_from_panel(
    tmp_path: Path, page: set[str], status: str
) -> None:
    """If the dialog shows neither Cancel nor Close, the session stops and presses nothing."""

    class ReadFromPanel(FakeCmore):
        """The buttons of the other pages are in the dialog too, but hidden."""

        def show_start_dialog(self) -> None:
            self.set_main(MAIN, enabled=False)
            closed = (2, lambda: self.set_main(MAIN))
            buttons: dict[str, tuple[int, Callable[[], None] | None]] = {
                "OK": (1, None),
                "Cancel": closed,
                "Close": closed,
            }
            hwnd = self.show("Start a Project : Version 9.03 ", buttons=buttons)
            self.kids[hwnd] = [
                dataclasses.replace(c, visible=c.text in page) for c in self.kids[hwnd]
            ]

    fake = ReadFromPanel()
    result, _ = run(tmp_path, fake)
    assert result["status"] == status, result["error"]
    pressed = [e for e in fake.events if e.startswith("Start a Project")]
    assert pressed == [f"Start a Project : Version 9.03 : {text}" for text in page]
    if not page:
        assert "shows no button 'Cancel' or 'Close' to press" in result["error"]


@pytest.mark.parametrize("slow", [{0}, {1}, {2}, {0, 1, 5}, set(range(100))])
def test_a_slow_look_at_the_windows_is_no_steady_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, slow: set[int]
) -> None:
    clock = [100.0]
    looks = [0]
    slept = [0.0]

    class Slow(FakeCmore):
        def windows(self, pid: int) -> list[cd.Window]:
            if looks[0] in slow:
                clock[0] += 4.9
            looks[0] += 1
            return super().windows(pid)

    def sleep(seconds: float) -> None:
        clock[0] += seconds
        slept[0] += seconds

    monkeypatch.setattr(
        _session, "time", types.SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep)
    )
    fake = Slow(start_dialog=False)
    pid = fake.launch(Path("EA-PGM.exe"), tmp_path)
    settings = cr.Settings(no_dialog=5.0, poll=0.25, timeout=600.0)
    cr.Session(fake, pid, tmp_path, settings).start()
    assert slept[0] >= 5.0


def test_the_fake_refuses_open_project_while_start_a_project_is_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def start_without_cancel(session: cr.Session) -> None:
        session.settle("startup", (), target=lambda w: w.title.startswith("Start a Project"))

    monkeypatch.setattr(cr.Session, "start", start_without_cancel)
    result, _ = run(tmp_path, FakeCmore())
    assert result["status"] == "failed"
    assert "Open Project while Start a Project was up" in result["error"]


@pytest.mark.parametrize("with_target", [True, False])
def test_settle_waits_for_a_progress_window_with_or_without_a_target(
    tmp_path: Path, with_target: bool
) -> None:
    # Start a Project is the target. Project Reading is up with it, and closes after three
    # polls. settle returns only once it has closed.
    fake = FakeCmore()
    pid = fake.launch(Path("EA-PGM.exe"), tmp_path)
    if not with_target:
        [start] = [w for w in fake.shown.values() if w.title.startswith("Start a Project")]
        del fake.shown[start.hwnd]
        fake.set_main(MAIN)
    reading = fake.show("Project Reading", texts=("Converting...",))
    closed_at: list[int] = []

    def poll(fake: FakeCmore) -> None:
        if reading in fake.shown and fake.windows_calls >= 3:
            del fake.shown[reading]
            closed_at.append(fake.windows_calls)

    fake.hooks["poll"] = poll
    session = cr.Session(fake, pid, tmp_path, FAST)
    if with_target:
        found = session.settle(
            "test", (cr.PROJECT_READING,), target=lambda w: w.title.startswith("Start a Project")
        )
        assert found.title.startswith("Start a Project")
    else:
        assert session.settle("test", (cr.PROJECT_READING,)).hwnd == fake.main
    # The window closes during the third poll, so settle polled until then.
    assert closed_at == [3]


def test_open_answers_the_prompts_of_an_older_project_and_closes_without_saving(
    tmp_path: Path,
) -> None:
    fake = FakeCmore(older=True)
    project = tmp_path / "sample_alarms_events.eap9"
    project.write_bytes(b"an EA9 project")
    result, out = run(tmp_path, fake, project)
    assert result["status"] == "ok", result["error"]
    assert prompts(result) == [
        "Start a Project",
        "Open dialog",
        "Older version",
        "Project Conversion",
        "Panel Resolution Difference",
        "Conversion Results",
        "Save changes",
    ]
    assert result["answered"][-1]["button"] == "&No"
    assert result["copy"]["sha256_after"] == result["copy"]["sha256"]
    assert project.read_bytes() == b"an EA9 project"


def test_open_closes_whats_new(tmp_path: Path) -> None:
    fake = FakeCmore(whats_new=True)
    result, _ = run(tmp_path, fake)
    assert result["status"] == "ok", result["error"]
    assert prompts(result)[0] == "What's New"
    assert "What's New: Close" in fake.events


def test_open_starts_without_the_start_dialog(tmp_path: Path) -> None:
    fake = FakeCmore(start_dialog=False)
    result, out = run(
        tmp_path, fake, save_as="saved.cmpv", settings=dataclasses.replace(FAST, no_dialog=0.05)
    )
    assert result["status"] == "ok", result["error"]
    assert prompts(result) == ["Open dialog", "Save As dialog"]
    assert (out / "saved.cmpv").read_bytes() == b"saved by the fake"


def test_start_answers_whats_new_without_the_start_dialog(tmp_path: Path) -> None:
    fake = FakeCmore(start_dialog=False, whats_new=True)
    result, _ = run(tmp_path, fake, settings=dataclasses.replace(FAST, no_dialog=0.05))
    assert result["status"] == "ok", result["error"]
    assert prompts(result) == ["What's New", "Open dialog"]


def test_start_cancels_a_start_dialog_that_comes_late(tmp_path: Path) -> None:
    # The main frame is enabled and alone for ten polls. That is less than no_dialog.
    def poll(fake: FakeCmore) -> None:
        if fake.windows_calls == 10:
            fake.show_start_dialog()

    fake = FakeCmore(start_dialog=False, hooks={"poll": poll})
    result, _ = run(tmp_path, fake)
    assert result["status"] == "ok", result["error"]
    assert prompts(result) == ["Start a Project", "Open dialog"]


@pytest.mark.parametrize(
    "gap",
    [
        pytest.param(lambda f: f.show("", cls="WindowsForms10.Window.8.app.0.1"), id="window"),
        pytest.param(lambda f: f.set_main(MAIN, enabled=False), id="disabled"),
        pytest.param(lambda f: f.set_main(f"{MAIN} - [x.cmpv - #1 Screen 1]"), id="title"),
    ],
)
def test_a_gap_restarts_the_wait_for_the_start_dialog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gap: Callable[[FakeCmore], None]
) -> None:
    # Each wait between two polls takes one second. The gap starts at second 4 and is over at
    # second 7, so the start ends five seconds later.
    clock = [0.0]
    monkeypatch.setattr(_session.time, "monotonic", lambda: clock[0])

    def sleep(seconds: float) -> None:
        clock[0] += 1

    monkeypatch.setattr(_session.time, "sleep", sleep)

    def poll(fake: FakeCmore) -> None:
        if clock[0] == 4:
            gap(fake)
        if clock[0] == 7:
            fake.shown = {fake.main: fake.shown[fake.main]}
            fake.set_main(MAIN)

    fake = FakeCmore(start_dialog=False, hooks={"poll": poll})
    pid = fake.launch(Path("EA-PGM.exe"), tmp_path)
    session = cr.Session(fake, pid, tmp_path, cr.Settings())
    session.start()
    assert clock[0] == 12
    assert session.answered == []


def test_start_stops_if_the_main_frame_stays_disabled(tmp_path: Path) -> None:
    fake = FakeCmore(start_dialog=False)
    fake.hooks["poll"] = lambda fake: fake.set_main(MAIN, enabled=False)
    result, _ = run(tmp_path, fake, settings=dataclasses.replace(FAST, timeout=0.2, no_dialog=0.0))
    assert result["error"].startswith("StepTimeoutError: 'startup' did not finish")
    assert fake.commands == []


def test_result_json_records_version_git_and_hashes(tmp_path: Path) -> None:
    fake = FakeCmore()
    result, out = run(tmp_path, fake, save_as="saved.cmpv")
    written = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert written == json.loads(json.dumps(result))
    assert written["ea_pgm"]["version"] == "9.3.0.111"
    assert (
        written["git"]["sha"]
        == subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    )
    source = cr.sha256(tmp_path / "source" / "base_T4W.cmpv")
    assert written["project"]["sha256"] == source
    assert written["copy"] == {"file": "base_T4W.cmpv", "sha256": source, "sha256_after": source}
    assert written["saved_as"] == {
        "file": "saved.cmpv",
        "sha256": cr.sha256(out / "saved.cmpv"),
    }


def test_record_dumps_every_step(tmp_path: Path) -> None:
    fake = FakeCmore()
    result, out = run(tmp_path, fake, save_as="saved.cmpv", record=True)
    assert result["status"] == "ok", result["error"]
    assert [Path(d).stem for d in result["dumps"]] == [
        "01_startup_Start_a_Project",
        "02_startup_done",
        "03_open_dialog",
        "04_open_done",
        "05_save_as_dialog",
        "06_save_as_done",
        "07_close_done",
    ]
    assert all((out / d).is_file() for d in result["dumps"])


# ---------------------------------------------------------------- windows it does not know


def _error_box(fake: FakeCmore) -> None:
    fake.show(
        MAIN,
        texts=("Error GUI-125 : This file is not in a recognizable format.",),
        buttons={"OK": (2, None)},
    )


def test_an_unknown_dialog_stops_the_run_with_a_dump(tmp_path: Path) -> None:
    fake = FakeCmore(hooks={"opened": _error_box})
    result, out = run(tmp_path, fake)
    assert result["status"] == "failed"
    assert result["error"].startswith("UnexpectedWindowError")
    assert "GUI-125" in result["error"]
    [dump] = result["dumps"]
    assert dump == "record/01_open_unexpected.json"
    data = json.loads((out / dump).read_text(encoding="utf-8"))
    assert MAIN in [w["title"] for w in data["windows"]]
    # The runner pressed nothing in the box, sent no Close Project, and ended EA-PGM.
    assert fake.events[-1] == "open base_T4W.cmpv"
    assert fake.shutdowns == 1
    assert not (tmp_path / "cmore.lock").exists()


def test_the_runner_presses_no_known_prompt_while_an_unknown_window_is_up(
    tmp_path: Path,
) -> None:
    fake = FakeCmore(older=True, hooks={"older": _error_box})
    project = tmp_path / "old.eap9"
    project.write_bytes(b"x")
    result, _ = run(tmp_path, fake, project)
    assert result["error"].startswith("UnexpectedWindowError")
    assert not any(e.startswith(f"{MAIN}: OK") for e in fake.events)


def test_a_window_that_closes_within_the_grace_time_is_ignored(tmp_path: Path) -> None:
    # EA-PGM shows the Property List's form as a top-level window for a moment after a
    # project opens. The fake shows such a form for three polls.
    flash: dict[str, int] = {}

    def opened(fake: FakeCmore) -> None:
        flash["hwnd"] = fake.show("", cls="WindowsForms10.Window.8.app.0.1")
        flash["until"] = fake.windows_calls + 3

    def poll(fake: FakeCmore) -> None:
        if flash.get("hwnd") in fake.shown and fake.windows_calls >= flash["until"]:
            del fake.shown[flash["hwnd"]]

    fake = FakeCmore(hooks={"opened": opened, "poll": poll})
    result, _ = run(tmp_path, fake, settings=dataclasses.replace(FAST, grace=5.0))
    assert result["status"] == "ok", result["error"]
    assert "hwnd" in flash and flash["hwnd"] not in fake.shown


@pytest.mark.parametrize("answers", [True, False])
def test_the_session_waits_for_a_main_frame_that_does_not_answer(
    tmp_path: Path, answers: bool
) -> None:
    # Such a frame has an empty title. FAST has a grace of 0, so an unknown dialog would stop the
    # run at once.
    busy: dict[str, typing.Any] = {}

    def opened(fake: FakeCmore) -> None:
        busy["frame"], busy["until"] = fake.shown[fake.main], fake.windows_calls + 3
        fake.shown[fake.main] = dataclasses.replace(busy["frame"], title="")

    def poll(fake: FakeCmore) -> None:
        if answers and busy.get("until") == fake.windows_calls:
            fake.shown[fake.main] = busy["frame"]

    fake = FakeCmore(hooks={"opened": opened, "poll": poll})
    result, _ = run(tmp_path, fake, settings=dataclasses.replace(FAST, timeout=0.3))
    assert "until" in busy
    if answers:
        assert result["status"] == "ok", result["error"]
    else:
        assert result["error"].startswith("StepTimeoutError")
        assert "Its main window did not answer." in result["error"]


def test_a_known_prompt_without_its_button_stops_the_run(tmp_path: Path) -> None:
    def broken(fake: FakeCmore) -> None:
        fake.show("Project Conversion", buttons={"Cancel": (2, None)})

    fake = FakeCmore(hooks={"opened": broken})
    result, out = run(tmp_path, fake)
    assert result["error"].startswith("UnexpectedWindowError")
    assert "no button 'OK'" in result["error"]
    assert (out / "record" / "01_open_no_button.json").is_file()


def test_a_step_that_never_ends_times_out_with_a_dump(tmp_path: Path) -> None:
    def stuck(fake: FakeCmore) -> None:
        fake.show("Project Reading", texts=("Converting...",))

    fake = FakeCmore(hooks={"opened": stuck})
    result, out = run(tmp_path, fake, settings=dataclasses.replace(FAST, timeout=0.2))
    assert result["error"].startswith("StepTimeoutError")
    assert "'open' did not finish within 0.2 s" in result["error"]
    assert (out / "record" / "01_open_timeout.json").is_file()
    assert fake.shutdowns == 1
    assert not (tmp_path / "cmore.lock").exists()


def test_a_dialog_that_does_not_close_after_the_press_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCmore()
    real_click = fake._send_click

    def click(hwnd: int, timeout: float) -> bool:
        if fake.text_of[hwnd] == "&Open":
            fake.clicks.append(hwnd)  # The press does nothing.
            return True
        return real_click(hwnd, timeout)

    monkeypatch.setattr(fake, "_send_click", click)
    result, out = run(tmp_path, fake, settings=dataclasses.replace(FAST, timeout=0.2))
    assert result["error"].startswith("StepTimeoutError")
    assert "'Open' did not close" in result["error"]
    assert (out / "record" / "01_open_not_closed.json").is_file()


def test_the_run_stops_when_ea_pgm_ends(tmp_path: Path) -> None:
    def crash(fake: FakeCmore) -> None:
        fake.dead = True

    fake = FakeCmore(hooks={"opened": crash})
    result, _ = run(tmp_path, fake)
    assert result["status"] == "failed"
    assert "has ended" in result["error"]
    assert fake.shutdowns == 1


CRASH = cd.Crash(
    time="2026-12-17T22:22:05Z",
    pid=4242,
    app="EA-PGM.exe",
    app_version="9.3.0.111",
    module="qwindows.dll",
    module_version="5.15.19.0",
    exception_code="c0000005",
    offset="0006a349",
)


def test_a_failed_run_waits_for_the_crash_in_the_application_log(tmp_path: Path) -> None:
    def crash(fake: FakeCmore) -> None:
        fake.dead = True

    fake = FakeCmore(hooks={"opened": crash})
    other = dataclasses.replace(CRASH, pid=1)
    fake.crash_log, fake.crash_delay = (CRASH, other), 2
    result, out = run(tmp_path, fake, settings=dataclasses.replace(FAST, crash_wait=30.0))
    assert result["status"] == "failed"
    assert result["crashes"] == [dataclasses.asdict(CRASH)]
    assert fake.crash_reads == 3
    saved = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert saved["crashes"] == result["crashes"]


def test_a_failed_run_with_no_crash_stops_reading_the_log_after_crash_wait(
    tmp_path: Path,
) -> None:
    fake = FakeCmore(hooks={"opened": lambda f: setattr(f, "dead", True)})
    result, _ = run(tmp_path, fake, settings=dataclasses.replace(FAST, crash_wait=0.05))
    assert result["status"] == "failed"
    assert result["crashes"] == []
    assert fake.crash_reads >= 2


def test_a_run_that_passes_reads_the_log_once(tmp_path: Path) -> None:
    fake = FakeCmore()
    fake.crash_delay = 100
    result, _ = run(tmp_path, fake, settings=dataclasses.replace(FAST, crash_wait=30.0))
    assert result["status"] == "ok", result["error"]
    assert result["crashes"] == []
    assert fake.crash_reads == 1


def test_a_log_that_cannot_be_read_is_recorded_and_the_run_goes_on(tmp_path: Path) -> None:
    class NoLog(FakeCmore):
        def crashes(self, pid, since):
            raise cd.DesktopError("wevtutil could not read the Application log: gone")

    result, _ = run(tmp_path, NoLog())
    assert result["status"] == "ok", result["error"]
    assert result["crashes"] == "DesktopError: wevtutil could not read the Application log: gone"


def test_save_as_stops_when_no_file_was_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCmore()
    real = fake._save_as_dialog

    def save_as_dialog() -> None:
        real()
        [dialog] = [w for w in fake.shown.values() if w.title == "Save As"]
        [save] = [c for c in fake.kids[dialog.hwnd] if c.text == "&Save"]
        name = "saved.cmpv"
        fake.actions[save.hwnd] = fake._closer(
            dialog.hwnd, "&Save", lambda: fake.set_main(f"{MAIN} - [{name} - #1 Screen 1]")
        )

    monkeypatch.setattr(fake, "_save_as_dialog", save_as_dialog)
    result, _ = run(tmp_path, fake, save_as="saved.cmpv")
    assert result["error"].startswith("RunnerError")
    assert "did not write" in result["error"]


def test_a_held_lock_starts_nothing(tmp_path: Path) -> None:
    (tmp_path / "cmore.lock").write_text("other run\n", encoding="utf-8")
    fake = FakeCmore()
    result, out = run(tmp_path, fake)
    assert result["error"].startswith("LockHeldError")
    assert fake.started == []
    assert (out / "result.json").is_file()
    assert (tmp_path / "cmore.lock").read_text(encoding="utf-8") == "other run\n"


def test_ctrl_c_is_recorded_and_raised(tmp_path: Path) -> None:
    def interrupt(fake: FakeCmore) -> None:
        raise KeyboardInterrupt

    fake = FakeCmore(hooks={"opened": interrupt})
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, fake)
    written = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert written["status"] == "failed"
    assert written["error"].startswith("KeyboardInterrupt")
    assert fake.shutdowns == 1
    assert not (tmp_path / "cmore.lock").exists()


def test_result_json_names_no_user_folder(tmp_path: Path) -> None:
    fake = FakeCmore(hooks={"opened": _error_box})
    result, out = run(tmp_path, fake)
    text = (out / "result.json").read_text(encoding="utf-8")
    assert result["error"].startswith("UnexpectedWindowError")
    assert result["project"]["file"] == "base_T4W.cmpv"
    assert "record/01_open_unexpected.json in --out" in result["error"]
    for folder in (tmp_path, Path.home()):
        for form in (str(folder), folder.as_posix()):
            assert form not in text
            assert json.dumps(form)[1:-1] not in text


# ---------------------------------------------------------------- arguments


@pytest.fixture
def project(tmp_path: Path) -> Path:
    path = tmp_path / "p.cmpv"
    path.write_bytes(b"p")
    return path


def test_check_paths_returns_the_copy_and_the_save_as(project: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert cr.check_paths(project, out, "s.cmpv") == (out / "p.cmpv", out / "s.cmpv")
    assert cr.check_paths(project, out, None) == (out / "p.cmpv", None)


def test_check_paths_refuses_a_folder_that_is_not_empty(project: Path, tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "mine.cmpv").write_bytes(b"keep")
    with pytest.raises(cr.RunnerError, match="not an empty folder"):
        cr.check_paths(project, tmp_path / "out", None)


def test_open_writes_nothing_when_the_folder_is_not_empty(project: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "p.cmpv").write_bytes(b"keep")
    fake = FakeCmore()
    with pytest.raises(cr.RunnerError, match="not an empty folder"):
        run(tmp_path, fake, project)
    assert [p.name for p in out.iterdir()] == ["p.cmpv"]
    assert (out / "p.cmpv").read_bytes() == b"keep"
    assert fake.started == []


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("sub/s.cmpv", "file name, not a path"),
        ("..\\s.cmpv", "file name, not a path"),
        ("s.eap9", "ends in .cmpv"),
        ("s", "ends in .cmpv"),
        ("P.cmpv", "name of the copy"),
    ],
)
def test_check_paths_refuses_a_bad_save_as(
    project: Path, tmp_path: Path, name: str, why: str
) -> None:
    with pytest.raises(cr.RunnerError, match=why):
        cr.check_paths(project, tmp_path / "out", name)


def test_check_paths_refuses_a_file_that_is_no_project(tmp_path: Path) -> None:
    text = tmp_path / "notes.txt"
    text.write_text("x")
    with pytest.raises(cr.RunnerError, match="not a C-more project"):
        cr.check_paths(text, tmp_path / "out", None)
    with pytest.raises(cr.RunnerError, match="is not a file"):
        cr.check_paths(tmp_path / "missing.cmpv", tmp_path / "out", None)


def test_main_reports_bad_arguments_and_starts_nothing(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "x").write_text("x")
    assert cr.main(["open", str(project), "--out", str(out)]) == 2
    assert "not an empty folder" in capsys.readouterr().err


# ---------------------------------------------------------------- live

EA9_SAMPLE = Path(
    r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project\sample_alarms_events.eap9"
)


def _ea_pgm_pids() -> set[int]:
    """Return the pid of every EA-PGM on this machine."""
    listed = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq EA-PGM.exe", "/NH", "/FO", "CSV"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {int(pid) for pid in re.findall(r'^"EA-PGM\.exe","(\d+)"', listed, re.MULTILINE)}


def own_slots() -> list[Path]:
    """Return the files of the C-more lock that name this process as their holder."""
    return [
        slot
        for slot in cd.lock_slots(cd.default_lock_path())
        if f"(pid {os.getpid()}," in (cd._read_line(slot) or "")
    ]


@pytest.fixture
def leaves_no_ea_pgm(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Check that no EA-PGM that this process started during the test still runs after it.

    The user, or a second run of the runner, may start C-more during the test.
    """
    started: set[int] = set()
    launch = cd.Win32Desktop._launch

    def note(self: cd.Win32Desktop, exe: Path, temp: Path) -> int:
        pid = launch(self, exe, temp)
        started.add(pid)
        return pid

    monkeypatch.setattr(cd.Win32Desktop, "_launch", note)
    yield
    assert started, "The test started no EA-PGM, so this check saw nothing."
    assert not started & _ea_pgm_pids()


@pytest.mark.cmore
def test_live_open_a_base_project_and_save_it_as(tmp_path: Path, leaves_no_ea_pgm: None) -> None:
    out = tmp_path / "out"
    result = cr.open_project(BASE_T4W, out, save_as="saved_T4W.cmpv")
    assert result["status"] == "ok", result["error"]
    assert prompts(result) == ["Start a Project", "Open dialog", "Save As dialog"]
    assert result["ea_pgm"]["version"].startswith("9.3.")
    assert result["project"]["sha256"] == cr.sha256(BASE_T4W)
    assert (out / "saved_T4W.cmpv").is_file()
    assert own_slots() == []


@pytest.mark.cmore
def test_live_open_an_ea9_project(tmp_path: Path, leaves_no_ea_pgm: None) -> None:
    if not EA9_SAMPLE.is_file():
        pytest.skip(f"{EA9_SAMPLE} is not installed")
    result = cr.open_project(EA9_SAMPLE, tmp_path / "out")
    assert result["status"] == "ok", result["error"]
    assert prompts(result) == [
        "Start a Project",
        "Open dialog",
        "Older version",
        "Project Conversion",
        "Panel Resolution Difference",
        "Conversion Results",
        "Save changes",
    ]
    assert result["copy"]["sha256_after"] == result["copy"]["sha256"]


@pytest.mark.cmore
def test_live_a_project_that_ea_pgm_cannot_read_stops_with_a_dump(
    tmp_path: Path, leaves_no_ea_pgm: None
) -> None:
    # The first 20000 bytes of a base project. EA-PGM answers with Error GUI-125, a message
    # box that the runner does not know.
    broken = tmp_path / "truncated_T4W.cmpv"
    broken.write_bytes(BASE_T4W.read_bytes()[:20000])
    out = tmp_path / "out"
    result = cr.open_project(broken, out)
    assert result["status"] == "failed"
    assert result["error"].startswith("UnexpectedWindowError")
    assert "GUI-125" in result["error"]
    assert (out / "record" / "01_open_unexpected.json").is_file()
    assert list((out / "record").glob("01_open_unexpected_*.png"))
    assert own_slots() == []


def test_error_text_holds_the_note_about_a_failed_cleanup() -> None:
    error = ValueError("the real error")
    assert cr.error_text(error) == "ValueError: the real error"
    error.add_note("The session's cleanup failed too. DesktopError: pid 11")
    assert cr.error_text(error) == (
        "ValueError: the real error The session's cleanup failed too. DesktopError: pid 11"
    )


# ---------------------------------------------------------------- the EA9 editor


def test_main_title_for_names_the_editor_and_the_file() -> None:
    assert cr.main_title_for("a.cmpv") == "C-more HMI (Ver9.03) - [a.cmpv - "
    assert (
        cr.main_title_for("a.eap9", cd.EA9) == "C-more Programming Software (Ver6.80) - [a.eap9 - "
    )


def test_the_ea9_editor_never_saves_changes_or_makes_a_copy() -> None:
    prompts = cr.prompts_for(cd.EA9)
    assert [p.button for p in prompts["close"]] == ["&No"]
    assert cr.EA9_OLDER_VERSION in prompts["open"]
    assert cr.EA9_OLDER_VERSION.button == "&No"


def test_check_paths_takes_the_suffix_of_the_editor(project: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert cr.check_paths(project, out, "s.eap9", ".eap9") == (out / "p.cmpv", out / "s.eap9")
    with pytest.raises(cr.RunnerError, match="ends in .eap9"):
        cr.check_paths(project, out, "s.cmpv", ".eap9")


def test_the_ea9_editor_refuses_a_cm5_project(project: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    with pytest.raises(cr.RunnerError, match="opens only .eap9 projects"):
        cr.open_project(project, out, editor=cd.EA9)
    assert not out.exists()
