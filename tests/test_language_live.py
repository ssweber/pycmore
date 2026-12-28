"""Live test that a Language Edit file from pycmore changes the text that its key names, and no other.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. It converts the project of
`tests/language_project.py`, which has every type of object with several texts under one name.
"""

from __future__ import annotations

import shutil
from collections import Counter
from pathlib import Path

import pytest

from pycmore import read_language_xls, set_language_text, write_language_xls
from pycmore.ea9.cmpv import convert_ea9
from pycmore.language import ALARM_SCREEN, MESSAGE_SCREEN, LanguageKey, LanguageRow
from pycmore.screens import write_ea9
from tests.language_project import build_project
from tests.test_cmore_runner import FIXTURES, cd, cr

pytestmark = pytest.mark.cmore

KIND = cr.KINDS["language"]
#: One text of each type of object that has several texts, and one of the second screen Tank. No
#: text is of an OffTextArray or a TextArray in Language1, because C-more can end after that.
CHANGES = {
    LanguageKey("Choices", "SE_Mode", "OnTextArray", 1): "Changed 1",
    LanguageKey("Choices", "SE_Hand", "OnTextArray", 1): "Changed 2",
    LanguageKey("Choices", "TD_Step", "EmbeddedDataArray", 2): "Changed 3",
    LanguageKey("Curves", "TR_Level", "LegendsArray", 1): "Changed 4",
    LanguageKey("Curves", "TR_Level", "YAxis_Label_TextArray", 0): "Changed 5",
    LanguageKey("5:Tank", "SE_Tank", "OnTextArray", 2): "Changed 6",
}
CHANGES_IN_LANGUAGE_2 = {
    LanguageKey("Choices", "SE_Mode", "OffTextArray", 1): "Geändert 1",
    LanguageKey("Choices", "VA_Inlet", "TextArray", 1): "Geändert 2",
}


def test_an_import_changes_only_the_texts_that_the_keys_name(tmp_path: Path) -> None:
    source, converted, out = tmp_path / "a.eap9", tmp_path / "a.cmpv", tmp_path / "out"
    write_ea9(source, *build_project())
    out.mkdir()
    owner = "live test of the index in Language Edit"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT)
        shutil.copyfile(converted, out / "opened.cmpv")
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(out / "opened.cmpv")

            def export(name: str) -> Path:
                return cr.export_kind(s, name, KIND, name)

            def import_rows(name: str) -> None:
                result = cr.import_file(s, name, KIND, out / f"{name}.xls", False, out / "log.csv")
                assert result["log"] is None
                assert [box["text"] for box in result["boxes"]] == [cr.IMPORT_COMPLETED]

            first = export("first")
            rows = read_language_xls(first)
            write_language_xls(out / "unchanged.xls", rows)
            import_rows("unchanged")
            second = export("second")
            # The Tag Name Database is where C-more ended after the import of some texts.
            cr.export_kind(s, "tags", cr.KINDS["tags"], "tags")

            wanted = set_language_text(rows, 1, CHANGES)
            wanted = set_language_text(wanted, 2, CHANGES_IN_LANGUAGE_2)
            changed = [wanted[key] for key in (*CHANGES, *CHANGES_IN_LANGUAGE_2)]
            write_language_xls(out / "changed.xls", changed)
            import_rows("changed")
            third = export("third")
            cr.export_kind(s, "tags_after", cr.KINDS["tags"], "tags_after")
            s.close()

    fixture = FIXTURES / "language-arrays" / "arrays_language.XLS"
    assert list(rows.items()) == list(read_language_xls(fixture).items())
    assert cr.normalize_rows(second, "Key4") == cr.normalize_rows(first, "Key4")
    assert list(read_language_xls(third).items()) == list(wanted.items())


def test_c_more_refuses_a_text_past_its_limit_in_every_language(tmp_path: Path) -> None:
    """`write_language_xls` checks these limits in all nine languages."""

    def rows(more: int) -> list[LanguageRow]:
        """Return rows with one text of the longest length plus *more* characters, in language 2 or 9."""
        found = []
        for screen, name, prop, limit, language in (
            (ALARM_SCREEN, "1", "Text", 64, 2),
            (ALARM_SCREEN, "2", "Text", 64, 9),
            (MESSAGE_SCREEN, "5", "Text", 200, 2),
            (MESSAGE_SCREEN, "8", "Text", 200, 9),
            ("Screen 1", "PB_Pump", "OffText", 500, 2),
            ("Screen 1", "PB_Fan", "OffText", 500, 9),
            ("Screen 1", "PB_Pump", "LabelText", 40, 2),
            ("Screen 1", "PB_Fan", "LabelText", 40, 9),
        ):
            key = LanguageKey(screen, name, prop)
            texts = [*project[key].texts]
            texts[language - 1] = "x" * (limit + more)
            found.append(LanguageRow(key, texts))
        return found

    project = read_language_xls(FIXTURES / "fixture_language.XLS")
    shutil.copyfile(FIXTURES / "fixture.cmpv", tmp_path / "opened.cmpv")
    logs = {}
    with cd.cmore_session("live test of the limits in Language Edit") as (desktop, pid):
        s = cr.Session(desktop, pid, tmp_path, cr.Settings())
        s.start()
        s.open(tmp_path / "opened.cmpv")
        cr.export_kind(s, "before", KIND, "before")
        for more in (0, 1):
            source = tmp_path / f"{more}.xls"
            write_language_xls(source, rows(more), check_limits=False)
            result = cr.import_file(s, str(more), KIND, source, False, tmp_path / f"{more}.csv")
            logs[more] = result["log"]
        s.close()
    assert logs[0] is None
    # The log has its own order. Each of the 8 rows is there.
    assert Counter(line["Message"] for line in logs[1]) == {
        f"The maximum number Language{language} characters was exceeded.": 4 for language in (2, 9)
    }
