"""Tests of the roundtrip command of devtools/cmore_runner.py.

The unit tests run it against ``FakeDatabases``, a model of the database windows, the import
and export dialogs, the boxes and the import log that live runs showed. The tests marked
``cmore`` drive EA-PGM 9.03 and run only with PYCMORE_LIVE=1.
"""

from __future__ import annotations

import csv
import dataclasses
import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from pycmore._xls import Cell, write_xls
from tests.test_cmore_runner import BASE_T4W, FAST, FakeCmore, _no_ea_pgm_runs, cd, cr

WINFORMS = "WindowsForms10.Window.8.app.0.297b065_r50_ad1"
ROLE_CHECK = cd.ROLE_CHECKBUTTON
ROLE_RADIO = cd.ROLE_RADIOBUTTON
# The identity columns of every kind. A row of two cells fills EventNo and MsgID.
HEADER = ["EventNo", "MsgID", "Key1", "Key2", "Key3"]
MARKER = ["marker", "*****"]
GUI_185 = (
    "Error GUI-185 : Import File is already opened, corrupted or invalid data. "
    "Please check the file and import again."
)
UNABLE_TO_ADD = "Unable to add to Event Manager Database."


class FakeDatabases(FakeCmore):
    """``FakeCmore`` with the Event Manager, the Message Database, the Tag Name Database and
    Language Edit.

    Each kind holds a table of rows, which its export writes as an ``.xls`` file. An import
    adds each row of the file that the table does not hold yet. *outcome* says how an import
    of a file named ``candidate.*`` ends:

    - ``"completed"``: the "Import Completed." box.
    - ``"warning"``: an import log with a "Warning" row and the rows added. No live run has
      shown such a row. The import dialog closes with the log.
    - ``"error-row"``: an import log with an "Error" row that holds no error code, as a live
      run showed for events whose tags were missing. The import dialog closes with the log,
      and nothing is imported.
    - ``"refused"``: an import log with GUI-185. The import dialog stays up, and nothing is
      imported.
    - ``"box"``: an error box. The import dialog stays up, and nothing is imported.

    With an overwrite option on, an imported row replaces each row of the table that has the
    same first cell. *pre_outcome* does the same for the other files. *drop* removes the last
    row that an import adds. *delete* is the first cell of rows that an import deletes.
    *stuck* names an option whose state a press does not change.
    """

    def __init__(
        self,
        *,
        outcome: str = "completed",
        pre_outcome: str = "completed",
        drop: bool = False,
        delete: str | None = None,
        stuck: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self.outcome = outcome
        self.pre_outcome = pre_outcome
        self.drop = drop
        self.delete = delete
        self.stuck = stuck
        self.tables: dict[str, list[list[Cell]]] = {
            name: [list(HEADER), list(MARKER), ["old", 1]] for name in cr.KINDS
        }
        self.imported: list[tuple[str, str, dict[str, bool]]] = []
        self.roles: dict[int, int] = {}
        self.checked: dict[int, bool] = {}

    # ---------------------------------------------------------------- building blocks

    def add_button(
        self,
        parent: int,
        text: str,
        action: Callable[[], None] | None = None,
        *,
        role: int = 43,
        checked: bool = False,
    ) -> int:
        """Add a button to *parent* that leaves it up when pressed."""
        button = self._control(parent, "WindowsForms10.BUTTON.app.0.297b065_r50_ad1", 0, text)
        self.kids[parent].append(button)
        self.roles[button.hwnd] = role
        self.checked[button.hwnd] = checked

        def press() -> None:
            self.events.append(f"{self.shown[parent].title}: {text}")
            if role in (ROLE_CHECK, ROLE_RADIO) and text != self.stuck:
                self.checked[button.hwnd] = role == ROLE_RADIO or not self.checked[button.hwnd]
            if action is not None:
                action()

        self.actions[button.hwnd] = press
        return button.hwnd

    def add_edit(self, parent: int, text: str) -> int:
        edit = self._control(parent, "WindowsForms10.EDIT.app.0.297b065_r50_ad1", 0, text)
        self.kids[parent].append(edit)
        return edit.hwnd

    def winform(self, title: str, owner: int | None = None, texts: tuple[str, ...] = ()) -> int:
        hwnd = self.show(title, cls=WINFORMS, texts=texts)
        if owner is not None:
            self.shown[hwnd] = dataclasses.replace(self.shown[hwnd], owner=owner)
        return hwnd

    def close(self, hwnd: int) -> None:
        self.shown.pop(hwnd, None)

    def option_states(self, hwnd: int) -> dict[str, bool]:
        return {
            c.text: self.checked[c.hwnd]
            for c in self.kids[hwnd]
            if self.roles.get(c.hwnd) in (ROLE_CHECK, ROLE_RADIO) and c.text is not None
        }

    # ---------------------------------------------------------------- the model

    def _database(self, kind: cr.Kind) -> None:
        assert kind.database is not None
        window = self.winform(kind.database)
        self.add_button(window, "Import", lambda: self._open_for_import(kind, window))
        if kind.export_dialog is not None:
            self.add_button(window, "Export", lambda: self._export_dialog(kind, window))
        self.add_button(window, "OK", lambda: self.close(window))
        self.add_button(window, "Cancel", lambda: self.close(window))

    def _open_for_import(self, kind: cr.Kind, owner: int | None) -> None:
        dialog = 0

        def opened() -> None:
            self._import_dialog(kind, Path(self.edit_text(dialog)), owner)

        dialog = self.show(
            "Open", edit_id=1148, buttons={"&Open": (1, opened), "Cancel": (2, None)}
        )

    def _import_dialog(self, kind: cr.Kind, path: Path, owner: int | None) -> None:
        dialog = self.winform(kind.import_dialog, owner, texts=kind.import_texts)
        for text, _ in kind.options:
            # The dialog opens with these options as EA-PGM's dialogs open.
            role = ROLE_RADIO if text == "Simple(Alarm)" else ROLE_CHECK
            self.add_button(dialog, text, role=role, checked=True)
        if kind.overwrite is not None:
            self.add_button(dialog, kind.overwrite, role=ROLE_CHECK, checked=False)
        self.add_button(dialog, "Import", lambda: self._import(kind, path, dialog))
        self.add_button(dialog, "Cancel", lambda: self.close(dialog))

    def _import(self, kind: cr.Kind, path: Path, dialog: int) -> None:
        self.imported.append((kind.name, path.name, self.option_states(dialog)))
        outcome = self.outcome if path.stem == "candidate" else self.pre_outcome
        if outcome in ("completed", "warning"):
            overwrite = any(on for text, on in self.imported[-1][2].items() if "verwrite" in text)
            self._add_rows(kind, path, overwrite)
        if outcome == "completed":

            def ok() -> None:
                self.close(dialog)

            self.show(cr.BOX_TITLE, texts=("Import Completed.",), buttons={"OK": (2, ok)})
        elif outcome == "box":
            self.show(cr.BOX_TITLE, texts=(GUI_185,), buttons={"OK": (2, None)})
        else:
            rows = {
                "refused": [["Error", "-", GUI_185], ["Error", "", "Error Detail : [EVT#110]"]],
                "error-row": [["Error", "1", UNABLE_TO_ADD]],
                "warning": [["Warning", "1", "Something to look at."]],
            }[outcome]
            self._log(kind, dialog, rows, closes_dialog=outcome != "refused")

    def _add_rows(self, kind: cr.Kind, path: Path, overwrite: bool) -> None:
        if path.suffix.lower() == ".csv":
            return  # The tags. No test exports them.
        # read_xls pads every row to the width of the sheet. The fake's table holds no padding.
        rows = [[value for _, value in row] for row in cr.normalize_rows(path)]
        table = self.tables[kind.name]
        added = [row for row in rows if row not in table]
        if self.drop and added:
            added.pop()
        if overwrite:
            # The first column is the identity of a row (EventNo in the fake's header).
            names = {row[0] for row in added}
            table[2:] = [row for row in table[2:] if row[0] not in names]
        table[2:2] = added
        table[2:] = [row for row in table[2:] if row[0] != self.delete]

    def _log(self, kind: cr.Kind, dialog: int, rows: list[list[str]], closes_dialog: bool) -> None:
        log = self.winform(f"{kind.database} Log View", owner=dialog)

        def save_as() -> None:
            save = 0

            def saved() -> None:
                path = Path(self.edit_text(save))
                with path.open("w", newline="", encoding="utf-8") as f:
                    csv.writer(f, quoting=csv.QUOTE_ALL).writerows(
                        [["Severity", "Event No.", "Message"], *rows]
                    )
                self.show(
                    "Export Log", texts=("Log file has been exported.",), buttons={"OK": (2, None)}
                )

            save = self.show("Save As", edit_id=1001, buttons={"&Save": (1, saved)})

        def ok() -> None:
            self.close(log)
            if closes_dialog:
                self.close(dialog)

        self.add_button(log, "Export", save_as)
        self.add_button(log, "OK", ok)

    def _export_dialog(self, kind: cr.Kind, owner: int | None) -> None:
        assert kind.export_dialog is not None
        dialog = self.winform(kind.export_dialog, owner, texts=kind.export_texts)
        name = self.add_edit(dialog, f"base{kind.export_name}")
        folder = self.add_edit(dialog, r"C:\somewhere")
        for text, _ in kind.export_options:
            self.add_button(dialog, text, role=ROLE_RADIO, checked=True)

        def export() -> None:
            path = Path(self.text_of[folder]) / f"{self.text_of[name]}.XLS"
            write_xls(path, "Sheet", self.tables[kind.name])
            self.events.append(f"export {path.name}")

            def ok() -> None:
                self.close(dialog)

            self.show(cr.BOX_TITLE, texts=("Export Completed.",), buttons={"OK": (2, ok)})

        self.add_button(dialog, "Export", export)
        self.add_button(dialog, "Cancel", lambda: self.close(dialog))

    # ---------------------------------------------------------------- Desktop

    def _post_command(self, hwnd: int, command_id: int) -> None:
        by_command = {k.open_command: k for k in cr.KINDS.values() if k.open_command}
        if command_id in by_command:
            self.commands.append((hwnd, command_id))
            self.events.append(f"command {cd.ALLOWED_COMMANDS[command_id]}")
            self._database(by_command[command_id])
        elif command_id == cd.LANGUAGE_IMPORT:
            self.commands.append((hwnd, command_id))
            self._open_for_import(cr.KINDS["language"], None)
        elif command_id == cd.LANGUAGE_EXPORT:
            self.commands.append((hwnd, command_id))
            self._export_dialog(cr.KINDS["language"], None)
        else:
            super()._post_command(hwnd, command_id)

    def accessible(self, hwnd: int) -> cd.Accessible | None:
        if hwnd in self.roles:
            text = self.text_of[hwnd]
            state = cd.STATE_CHECKED if self.checked[hwnd] else 0
            return cd.Accessible(name=text, role=self.roles[hwnd], state=state)
        return super().accessible(hwnd)


def make_xls(path: Path, rows: Sequence[Sequence[Cell]]) -> Path:
    write_xls(path, "Sheet", rows)
    return path


@pytest.fixture
def candidate(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    source.mkdir(exist_ok=True)
    return make_xls(source / "events.xls", [HEADER, MARKER, ["new", 2], ["new", 3]])


def trip(
    tmp_path: Path,
    fake: FakeDatabases,
    candidate: Path,
    kind: str = "events-simple",
    **kwargs,
) -> tuple[dict, Path]:
    project = tmp_path / "source" / "base_T4W.cmpv"
    project.parent.mkdir(exist_ok=True)
    project.write_bytes(b"the base project")
    out = tmp_path / "out"
    result = cr.roundtrip(
        kind,
        candidate,
        project,
        out,
        settings=FAST,
        lock_path=tmp_path / "cmore.lock",
        exe=Path("EA-PGM.exe"),
        desktop_factory=lambda: fake,
        **kwargs,
    )
    return result, out


# ---------------------------------------------------------------- normalize_rows


def test_normalize_rows_keeps_the_type_of_each_xls_cell(tmp_path: Path) -> None:
    path = make_xls(tmp_path / "a.xls", [["a", 1, 1.5, True, ""], ["", "", ""], [" b ", "", "c"]])
    assert cr.normalize_rows(path) == [
        (("str", "a"), ("int", 1), ("float", 1.5), ("bool", True)),
        (("str", " b "), ("str", ""), ("str", "c")),
    ]


def test_normalize_rows_reads_csv_cells_as_cp1252_text(tmp_path: Path) -> None:
    path = tmp_path / "a.csv"
    path.write_bytes(b'"caf\xe9",5,""\r\n,,\r\n"x"\r\n')
    assert cr.normalize_rows(path) == [(("str", "café"), ("str", "5")), (("str", "x"),)]


def test_a_number_cell_differs_from_the_same_number_as_text(tmp_path: Path) -> None:
    xls = cr.normalize_rows(make_xls(tmp_path / "a.xls", [[5, True]]))
    text = cr.normalize_rows(make_xls(tmp_path / "b.xls", [["5", 1]]))
    assert xls != text
    assert cr.compare(xls, [], text, (0,))["missing"] == [[5, True]]


def test_normalize_rows_refuses_another_suffix(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_text("a")
    with pytest.raises(cr.RunnerError, match="only .xls and .csv"):
        cr.normalize_rows(path)


# ---------------------------------------------------------------- compare and verdict


def _rows(*rows: tuple) -> list[cr.Row]:
    return [tuple((type(c).__name__, c) for c in row) for row in rows]


def test_compare_checks_the_candidate_against_what_the_import_added() -> None:
    before = _rows(("H",), ("old", 1))
    after = _rows(("H",), ("old", 1), ("new", 2))
    assert cr.compare(_rows(("H",), ("new", 2)), before, after, (0,)) == {
        "equal": True,
        "missing": [],
        "unexpected": [],
        "removed": [],
        "deleted": [],
    }


def test_compare_names_missing_unexpected_removed_and_deleted_rows() -> None:
    before = _rows(("H",), ("old", 1))
    after = _rows(("H",), ("old", 9), ("extra",))
    diff = cr.compare(_rows(("H",), ("new", 2)), before, after, (0,))
    assert diff == {
        "equal": False,
        "missing": [["new", 2]],
        "unexpected": [["old", 9], ["extra"]],
        "removed": [["old", 1]],
        "deleted": [["old", 1]],
    }


def test_compare_fails_a_row_that_the_import_deleted() -> None:
    # The base holds A and B, and the candidate C. The import deleted B and added C.
    before = _rows(("H",), ("A", 1), ("B", 2))
    after = _rows(("H",), ("A", 1), ("C", 3))
    diff = cr.compare(_rows(("H",), ("C", 3)), before, after, (0,))
    assert diff["missing"] == diff["unexpected"] == []
    assert diff["deleted"] == [["B", 2]]
    assert not diff["equal"]


def test_compare_accepts_a_row_that_a_candidate_row_replaced() -> None:
    before = _rows(("H",), ("A", 1), ("B", 2))
    after = _rows(("H",), ("A", 1), ("B", 5))
    diff = cr.compare(_rows(("H",), ("B", 5)), before, after, (0,))
    assert diff["removed"] == [["B", 2]]
    assert diff["deleted"] == []
    assert diff["equal"]


def test_compare_matches_on_every_identity_column() -> None:
    # Language Edit rows: Key1, Key2, Key3, a text and Key4. Key4 is not part of the identity.
    before = _rows(("S", "PB", "OnText", "old", "01"))
    after = _rows(("S", "PB", "OffText", "new", "01"))
    diff = cr.compare(after, before, after, (0, 1, 2))
    assert diff["deleted"] == [["S", "PB", "OnText", "old", "01"]]
    assert cr.compare(
        _rows(("S", "PB", "OnText", "new", "07")),
        before,
        _rows(("S", "PB", "OnText", "new", "07")),
        (0, 1, 2),
    )["equal"]


def test_identity_columns_finds_the_names_in_the_header() -> None:
    header = _rows(("Key1", "Key2", "Key3", "Language1"))[0]
    assert cr.identity_columns(header, ("Key1", "Key2", "Key3")) == (0, 1, 2)
    with pytest.raises(cr.RunnerError, match="does not name all of"):
        cr.identity_columns(header, ("EventNo",))


def test_every_kind_that_round_trips_names_its_identity() -> None:
    assert {name: cr.KINDS[name].identity for name in cr.ROUNDTRIP_KINDS} == {
        "events-simple": ("EventNo",),
        "language": ("Key1", "Key2", "Key3"),
        "messages": ("MsgID",),
    }


def test_compare_counts_a_row_that_appears_twice() -> None:
    diff = cr.compare(_rows(("a",), ("a",)), [], _rows(("a",)), (0,))
    assert diff["missing"] == [["a"]]


def _outcome(boxes: Sequence[str] = (), log: list[dict[str, str]] | None = None) -> dict:
    return {"boxes": [{"title": cr.BOX_TITLE, "text": t} for t in boxes], "log": log}


@pytest.mark.parametrize(
    ("outcome", "equal", "expected"),
    [
        (_outcome(["Import Completed."]), True, (cr.ACCEPTED, [])),
        (_outcome(["Import Completed."]), False, (cr.MISMATCH, [])),
        (_outcome(["Something failed."]), True, (cr.REFUSED, ["Something failed."])),
        (
            _outcome(log=[{"Severity": "Warning", "Message": "Look."}]),
            True,
            (cr.ACCEPTED_WITH_WARNINGS, []),
        ),
        (
            _outcome(log=[{"Severity": "Error", "Message": UNABLE_TO_ADD}]),
            True,
            (cr.REFUSED, [f"Error | {UNABLE_TO_ADD}"]),
        ),
        (
            _outcome(log=[{"Severity": "Warning", "Message": GUI_185}]),
            True,
            (cr.REFUSED, [f"Warning | {GUI_185}"]),
        ),
        (
            _outcome(log=[{"Severity": "Error", "Message": GUI_185}, {"Message": "Detail"}]),
            True,
            (cr.REFUSED, [f"Error | {GUI_185}"]),
        ),
    ],
)
def test_verdict(outcome: dict, equal: bool, expected: tuple) -> None:
    assert cr.verdict(outcome, {"equal": equal}) == expected


def test_read_log_keys_each_row_by_the_header(tmp_path: Path) -> None:
    path = tmp_path / "log.csv"
    path.write_bytes(b'"Severity","Message"\r\n"Error","a, b"\r\n\r\n')
    assert cr.read_log(path) == [{"Severity": "Error", "Message": "a, b"}]


# ---------------------------------------------------------------- the roundtrip command


def test_roundtrip_exports_imports_exports_and_accepts(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases()
    result, out = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.ACCEPTED
    assert result["diff"]["equal"]
    assert fake.events == [
        "Start a Project : Version 9.03 : Cancel",
        "command Open Project",
        "Open: &Open",
        "open base_T4W.cmpv",
        "command Event Manager",
        "Event Manager: Export",
        "Export Event Manager Database: Export",
        "export before.XLS",
        "C-more HMI: OK",
        "Event Manager: OK",
        "command Event Manager",
        "Event Manager: Import",
        "Open: &Open",
        "Import Event Manager Database: Import",
        "C-more HMI: OK",
        "Event Manager: OK",
        "command Event Manager",
        "Event Manager: Export",
        "Export Event Manager Database: Export",
        "export after.XLS",
        "C-more HMI: OK",
        "Event Manager: OK",
        "command Close Project",
        "closed",
    ]
    assert fake.imported == [
        (
            "events-simple",
            "candidate.xls",
            {"Simple(Alarm)": True, "Overwrite Existing Event Manager": False},
        )
    ]
    assert result["import"]["boxes"] == [{"title": "C-more HMI", "text": "Import Completed."}]
    assert result["import"]["log"] is None
    assert result["candidate"] == {"file": "events.xls", "sha256": cr.sha256(candidate)}
    assert result["before"]["file"] == "before.XLS"
    assert result["after"] == {
        "file": "after.XLS",
        "sha256": cr.sha256(out / "after.XLS"),
        "rows": 5,
    }
    assert sorted(p.name for p in out.iterdir()) == [
        "after.XLS",
        "base_T4W.cmpv",
        "before.XLS",
        "candidate.xls",
        "result.json",
    ]
    assert json.loads((out / "result.json").read_text(encoding="utf-8")) == result
    assert fake.shutdowns == 1
    assert not (tmp_path / "cmore.lock").exists()


def test_roundtrip_types_the_out_folder_and_the_export_names(
    tmp_path: Path, candidate: Path
) -> None:
    fake = FakeDatabases()
    result, out = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    out = out.resolve()
    assert [text for _, text in fake.texts] == [
        str(out / "base_T4W.cmpv"),
        "before",
        str(out),
        str(out / "candidate.xls"),
        "after",
        str(out),
    ]


def test_roundtrip_with_overwrite_checks_the_overwrite_box(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases()
    result, _ = trip(tmp_path, fake, candidate, overwrite=True)
    assert result["status"] == "ok", result["error"]
    [(_, _, options)] = fake.imported
    assert options["Overwrite Existing Event Manager"] is True
    assert result["import"]["options"]["Overwrite Existing Event Manager"] is True


def test_an_option_that_does_not_change_stops_the_run(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases(stuck="Overwrite Existing Event Manager")
    result, _ = trip(tmp_path, fake, candidate, overwrite=True)
    assert result["status"] == "failed"
    assert "is not checked after the runner pressed it" in result["error"]
    assert fake.imported == []
    assert fake.shutdowns == 1


def test_a_refusal_in_the_log_gives_refused_and_cancels_the_import(
    tmp_path: Path, candidate: Path
) -> None:
    fake = FakeDatabases(outcome="refused")
    result, out = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.REFUSED
    assert result["refusal"] == [
        f"Error | - | {GUI_185}",
        "Error |  | Error Detail : [EVT#110]",
    ]
    assert result["import"]["log_file"] == "import_log.csv"
    assert len(result["import"]["log"]) == 2
    assert (out / "import_log.csv").is_file()
    assert "Import Event Manager Database: Cancel" in fake.events
    assert result["diff"]["missing"] == [["new", 2], ["new", 3]]


def test_an_error_row_without_a_code_gives_refused_and_lets_the_dialog_close(
    tmp_path: Path, candidate: Path
) -> None:
    fake = FakeDatabases(outcome="error-row")
    result, _ = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.REFUSED
    assert result["refusal"] == [f"Error | 1 | {UNABLE_TO_ADD}"]
    assert "Import Event Manager Database: Cancel" not in fake.events
    assert result["diff"]["missing"] == [["new", 2], ["new", 3]]


def test_a_log_of_warnings_gives_accepted_with_warnings(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases(outcome="warning")
    result, _ = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.ACCEPTED_WITH_WARNINGS
    assert result["diff"]["equal"]
    assert "Import Event Manager Database: Cancel" not in fake.events
    assert [a["prompt"] for a in result["answered"]].count("Log exported") == 1


def test_an_error_box_gives_refused(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases(outcome="box")
    result, _ = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.REFUSED
    assert result["refusal"] == [GUI_185]


def test_rows_that_differ_give_mismatch(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases(drop=True)
    result, _ = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.MISMATCH
    assert result["diff"]["missing"] == [["new", 3]]


def test_a_row_that_the_import_deleted_gives_mismatch(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases(delete="old")
    result, _ = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.MISMATCH
    assert result["diff"]["missing"] == result["diff"]["unexpected"] == []
    assert result["diff"]["deleted"] == [["old", 1]]


def test_a_row_that_an_overwrite_replaced_is_accepted(tmp_path: Path) -> None:
    candidate = make_xls(tmp_path / "events.xls", [HEADER, MARKER, ["old", 5]])
    fake = FakeDatabases()
    result, _ = trip(tmp_path, fake, candidate, overwrite=True)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.ACCEPTED
    assert result["diff"]["removed"] == [["old", 1]]
    assert result["diff"]["deleted"] == []
    assert fake.tables["events-simple"][2:] == [["old", 5]]


def test_main_exits_1_unless_the_verdict_is_accepted(
    tmp_path: Path, candidate: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for verdict, code in ((cr.ACCEPTED, 0), (cr.REFUSED, 1)):
        monkeypatch.setattr(
            cr, "roundtrip", lambda *a, v=verdict, **k: {"status": "ok", "verdict": v}
        )
        args = ["roundtrip", "events-simple", str(candidate), "--project", "p", "--out", "o"]
        assert cr.main(args) == code


def test_pre_files_are_imported_first_without_overwrite(tmp_path: Path, candidate: Path) -> None:
    tags = tmp_path / "source" / "tags.csv"
    tags.write_bytes(b'"ProtocolID","DeviceName","TagName"\r\n')
    fake = FakeDatabases()
    result, out = trip(tmp_path, fake, candidate, pre=[("tags", tags)], overwrite=True)
    assert result["status"] == "ok", result["error"]
    assert [(kind, name) for kind, name, _ in fake.imported] == [
        ("tags", "pre1_tags.csv"),
        ("events-simple", "candidate.xls"),
    ]
    assert fake.imported[0][2] == {
        "My file contains a Header Row": True,
        "Overwrite Existing Tags": False,
    }
    [pre] = result["pre"]
    assert pre["kind"] == "tags"
    assert pre["source"] == "tags.csv"
    assert pre["sha256"] == cr.sha256(tags)
    assert (out / "pre1_tags.csv").read_bytes() == tags.read_bytes()


def test_a_pre_file_with_a_log_stops_the_run(tmp_path: Path, candidate: Path) -> None:
    tags = tmp_path / "source" / "tags.csv"
    tags.write_bytes(b"x")
    fake = FakeDatabases(pre_outcome="warning")
    result, _ = trip(tmp_path, fake, candidate, pre=[("tags", tags)])
    assert result["status"] == "failed"
    assert result["verdict"] is None
    assert "The --pre import of tags.csv" in result["error"]
    assert result["pre"][0]["log"] is not None
    assert fake.shutdowns == 1
    assert not (tmp_path / "cmore.lock").exists()


@pytest.mark.parametrize("kind", ["messages", "language"])
def test_the_other_kinds_round_trip(tmp_path: Path, candidate: Path, kind: str) -> None:
    fake = FakeDatabases()
    result, _ = trip(tmp_path, fake, candidate, kind=kind)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.ACCEPTED
    assert [k for k, _, _ in fake.imported] == [kind]


def test_language_opens_its_dialogs_from_the_main_frame(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases()
    result, _ = trip(tmp_path, fake, candidate, kind="language")
    assert result["status"] == "ok", result["error"]
    assert [c for _, c in fake.commands] == [
        cd.OPEN_PROJECT,
        cd.LANGUAGE_EXPORT,
        cd.LANGUAGE_IMPORT,
        cd.LANGUAGE_EXPORT,
        cd.CLOSE_PROJECT,
    ]


def test_an_unknown_window_during_the_import_stops_the_run(tmp_path: Path, candidate: Path) -> None:
    def surprise(fake: FakeCmore) -> None:
        if fake.imported:
            del fake.hooks["poll"]
            fake.show("Surprise", texts=("?",))

    fake = FakeDatabases(hooks={"poll": surprise})
    result, out = trip(tmp_path, fake, candidate)
    assert result["status"] == "failed"
    assert result["error"].startswith("UnexpectedWindowError")
    assert "'Surprise'" in result["error"]
    assert (out / result["dumps"][-1]).is_file()
    assert fake.shutdowns == 1


def test_roundtrip_result_json_names_no_user_folder(tmp_path: Path, candidate: Path) -> None:
    fake = FakeDatabases(outcome="refused")
    result, out = trip(tmp_path, fake, candidate)
    assert result["status"] == "ok", result["error"]
    text = (out / "result.json").read_text(encoding="utf-8")
    for folder in (tmp_path, Path.home()):
        for form in (str(folder), folder.as_posix()):
            assert json.dumps(form)[1:-1] not in text


# ---------------------------------------------------------------- arguments


@pytest.mark.parametrize(
    ("kind", "name", "pre", "overwrite", "message"),
    [
        ("tags", "a.csv", [], False, "roundtrip takes one of"),
        ("events-simple", "a.csv", [], False, r"from \['.xls'\] files"),
        ("events-simple", "a.xls", [("nope", "a.xls")], False, "--pre takes one of"),
        ("events-simple", "a.xls", [("tags", "a.xls")], False, r"from \['.csv'\] files"),
        ("events-simple", "a.xls", [("tags", "missing.csv")], False, "is not a file"),
        ("language", "a.xls", [], True, "has no overwrite option"),
    ],
)
def test_check_roundtrip_refuses_bad_arguments(
    tmp_path: Path, kind: str, name: str, pre: list, overwrite: bool, message: str
) -> None:
    for file in ("a.csv", "a.xls", "p.cmpv"):
        (tmp_path / file).write_bytes(b"x")
    with pytest.raises(cr.RunnerError, match=message):
        cr.check_roundtrip(
            kind,
            tmp_path / name,
            tmp_path / "p.cmpv",
            tmp_path / "out",
            [(k, tmp_path / p) for k, p in pre],
            overwrite,
        )
    assert not (tmp_path / "out").exists()


def test_main_refuses_a_kind_it_does_not_round_trip(capsys: pytest.CaptureFixture) -> None:
    with pytest.raises(SystemExit):
        cr.main(["roundtrip", "tags", "a.csv", "--project", "p", "--out", "o"])
    assert "invalid choice: 'tags'" in capsys.readouterr().err


# ---------------------------------------------------------------- live

SPIKE = Path(__file__).resolve().parents[1] / "spike" / "captures"


def _live_tags(path: Path) -> Path:
    from pycmore import Tag, write_tags_csv

    write_tags_csv(path, [Tag(f"C{i}", "Discrete", f"C{i}", "DEV001", 113) for i in range(1, 6)])
    return path


@pytest.mark.cmore
def test_live_events_simple_accepts_the_spike_capture_rows(tmp_path: Path) -> None:
    from pycmore import read_events_xls, write_events_xls

    candidate = tmp_path / "events.xls"
    write_events_xls(candidate, read_events_xls(SPIKE / "EvtMgr_simple_cmore903.XLS"))
    result = cr.roundtrip(
        "events-simple",
        candidate,
        BASE_T4W,
        tmp_path / "out",
        pre=[("tags", _live_tags(tmp_path / "tags.csv"))],
    )
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.ACCEPTED
    assert result["diff"] == {
        "equal": True,
        "missing": [],
        "unexpected": [],
        "removed": [],
        "deleted": [],
    }
    assert result["copy"]["sha256_after"] == result["copy"]["sha256"]
    assert _no_ea_pgm_runs()
    assert not cd.default_lock_path().exists()


@pytest.mark.cmore
def test_live_events_simple_refuses_the_xlwt_file_with_gui_185(tmp_path: Path) -> None:
    result = cr.roundtrip(
        "events-simple",
        SPIKE / "EvtMgr_gen_xlwt_refused.xls",
        BASE_T4W,
        tmp_path / "out",
        pre=[("tags", _live_tags(tmp_path / "tags.csv"))],
    )
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.REFUSED
    assert any("GUI-185" in text for text in result["refusal"])
    assert _no_ea_pgm_runs()
    assert not cd.default_lock_path().exists()
