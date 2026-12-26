"""Write the files of the live round trips (issue #16) from the candidates in `tests/`.

    uv run python -m tests.roundtrip_candidates OUT

`FILES` maps each file name to the function that returns its bytes. Each function builds the
file from dataclasses with pycmore's writers, or with pyclickplc's `write_csv` for the CLICK
preset. `tests/fixtures/cmore/v9.03/roundtrip/README.md` says which run imported which file,
and `test_roundtrip_evidence.py` checks that each `result.json` there names the hash of a
file that this module writes.
"""

from __future__ import annotations

import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from pycmore import (
    format_events_all_xls,
    format_events_xls,
    format_language_xls,
    format_messages_xls,
    format_tags_csv,
)
from pycmore._clicks import nickname_tags
from pycmore.tags import Device
from tests import (
    click_candidates,
    event_all_candidates,
    event_candidates,
    language_candidates,
    message_candidates,
    tag_candidates,
)


def _tags(build: Callable[[], list], check_limits: bool = True) -> Callable[[], bytes]:
    return lambda: format_tags_csv(build(), check_limits=check_limits).encode("cp1252")


def _click(build: Callable[[], list]) -> Callable[[], bytes]:
    def write() -> bytes:
        from pyclickplc import write_csv

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "click.csv"
            write_csv(path, build())
            return path.read_bytes()

    return write


def _click_expect(build: Callable[[], list]) -> Callable[[], bytes]:
    return lambda: format_tags_csv(nickname_tags(Device("click"), build())).encode("cp1252")


FILES: dict[str, Callable[[], bytes]] = {
    "tags.csv": _tags(tag_candidates.build_candidate_tags),
    "jet_tags.csv": _tags(tag_candidates.build_jet_tags),
    # The limits files hold a value one past each limit, so that C-more shows its refusal.
    "tags_limits.csv": _tags(tag_candidates.build_limit_tags, check_limits=False),
    "project_tags.csv": _tags(tag_candidates.build_project_tags),
    "click.csv": _click(click_candidates.build_candidate_records),
    "click_expect.csv": _click_expect(click_candidates.build_candidate_records),
    "events.xls": lambda: format_events_xls(event_candidates.build_candidate_events()),
    "events_limits.xls": lambda: format_events_xls(
        event_candidates.build_limit_events(), check_limits=False
    ),
    "events_missing_tag.xls": lambda: format_events_xls(
        event_candidates.build_missing_tag_events()
    ),
    "events_duplicate.xls": event_candidates.format_duplicate_events,
    "events_old.xls": lambda: format_events_xls(event_candidates.build_overwrite_events()[0]),
    "events_new.xls": lambda: format_events_xls(event_candidates.build_overwrite_events()[1]),
    "events_all.xls": lambda: format_events_all_xls(
        event_all_candidates.build_candidate_events_all()
    ),
    "events_all_limits.xls": lambda: format_events_all_xls(
        event_all_candidates.build_limit_events_all(), check_limits=False
    ),
    "events_all_refusals.xls": lambda: format_events_all_xls(
        event_all_candidates.build_refused_events_all(), check_limits=False
    ),
    "events_all_tags.csv": _tags(event_all_candidates.build_all_tags),
    "messages.xls": lambda: format_messages_xls(message_candidates.build_candidate_messages()),
    "messages_255.xls": lambda: format_messages_xls(message_candidates.build_max_messages()),
    "jet_messages.xls": lambda: format_messages_xls(message_candidates.build_jet_messages()),
    "messages_limits.xls": lambda: format_messages_xls(
        message_candidates.build_limit_messages(), check_limits=False
    ),
    **{
        f"language_{name}.xls": (
            lambda rows=rows, name=name: format_language_xls(rows, check_limits=name != "limits")
        )
        for name, rows in language_candidates.candidates().items()
    },
}


def write_files(out: Path) -> list[Path]:
    """Write every file of `FILES` to the folder *out* and return their paths."""
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, build in FILES.items():
        path = out / name
        path.write_bytes(build())
        paths.append(path)
    return paths


if __name__ == "__main__":
    for written in write_files(Path(sys.argv[1])):
        print(written)
