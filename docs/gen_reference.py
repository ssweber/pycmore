"""Generate the API reference pages for the pycmore documentation build."""

from __future__ import annotations

import argparse
import shutil
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from importlib import import_module
from pathlib import Path

PACKAGE = "pycmore"
DOCS_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class ReferencePage:
    slug: str
    title: str
    summary: str
    symbols: tuple[str, ...]


# _validate_manifest stops the build if these pages and pycmore.__all__ differ.
PAGES: tuple[ReferencePage, ...] = (
    ReferencePage(
        slug="tags",
        title="Tags API",
        summary="Tags, and the CSV file of C-more's Tag Name Database.",
        symbols=("Tag", "TagDataType", "read_tags_csv", "write_tags_csv", "format_tags_csv"),
    ),
    ReferencePage(
        slug="events",
        title="Events API",
        summary=(
            "Events with their triggers and actions, and the `.xls` files of C-more's "
            "Event Manager. The functions with `all` in their name use the All layout. "
            "The others use the Simple (Alarm Only) layout."
        ),
        symbols=(
            "Event",
            "read_events_xls",
            "write_events_xls",
            "format_events_xls",
            "read_events_all_xls",
            "write_events_all_xls",
            "format_events_all_xls",
            "TagTrigger",
            "ScheduleTrigger",
            "ScreenTrigger",
            "TagCombinationTrigger",
            "AlarmAction",
            "TagAction",
            "TagCopyAction",
            "SoundAction",
            "ScreenCaptureAction",
            "MailAction",
            "FTPAction",
            "BacklightAction",
            "ScreenChangeAction",
            "MessageBoxAction",
            "MathAction",
            "TriggerDataType",
            "TriggerState",
            "Weekday",
            "ScreenState",
            "SpecialScreen",
            "MessageBoxIcon",
            "ValueFormat",
            "MathFormat",
        ),
    ),
    ReferencePage(
        slug="messages",
        title="Messages API",
        summary="Messages, and the `.xls` file of C-more's Message Database.",
        symbols=(
            "Message",
            "read_messages_xls",
            "write_messages_xls",
            "format_messages_xls",
            "MAX_MESSAGES_PER_OBJECT",
        ),
    ),
    ReferencePage(
        slug="language",
        title="Language Edit API",
        summary=(
            "The texts of a project in C-more's nine languages, and the `.xls` file of "
            "Language Edit."
        ),
        symbols=(
            "LanguageRow",
            "LanguageKey",
            "read_language_xls",
            "write_language_xls",
            "format_language_xls",
            "set_language_text",
            "MESSAGE_SCREEN",
            "ALARM_SCREEN",
            "MESSAGE_BOX_SCREEN",
            "LANGUAGES",
        ),
    ),
    ReferencePage(
        slug="click",
        title="CLICK API",
        summary="C-more tags from CLICK nicknames. These functions need the `click` extra.",
        symbols=("tags_from_nicknames", "click_tag"),
    ),
    ReferencePage(
        slug="colors",
        title="Colors API",
        summary="The color of a message, an alarm or a message box.",
        symbols=("Color",),
    ),
)


def _validate_manifest() -> None:
    """Raise ``RuntimeError`` if PAGES and ``pycmore.__all__`` disagree."""
    exported = set(import_module(PACKAGE).__all__)
    counts = Counter(symbol for page in PAGES for symbol in page.symbols)

    duplicates = sorted(symbol for symbol, count in counts.items() if count > 1)
    missing = sorted(exported - set(counts))
    extra = sorted(set(counts) - exported)

    parts: list[str] = []
    if duplicates:
        parts.append(f"On two pages: {', '.join(duplicates)}.")
    if missing:
        parts.append(f"On no page: {', '.join(missing)}.")
    if extra:
        parts.append(f"Not in __all__: {', '.join(extra)}.")
    if parts:
        raise RuntimeError(
            f"The API reference pages do not match {PACKAGE}.__all__. {' '.join(parts)}"
        )


def _write_text(output_dir: Path, relative_path: Path, text: str) -> Path:
    destination = output_dir / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text.rstrip() + "\n", encoding="utf-8")
    return destination


def _write_reference_page(page: ReferencePage, output_dir: Path) -> Path:
    lines = [f"# {page.title}", "", page.summary, ""]
    package = import_module(PACKAGE)
    for symbol in page.symbols:
        lines.append(f"::: {PACKAGE}.{symbol}")
        value = getattr(package, symbol)
        if isinstance(value, type) and issubclass(value, Enum):
            # The members of an enum have no docstrings. List them all the same.
            lines.extend(["    options:", "      show_if_no_docstring: true"])
        lines.append("")
    return _write_text(output_dir, Path("reference/api") / f"{page.slug}.md", "\n".join(lines))


def _write_index(output_dir: Path) -> Path:
    lines = [
        "# API Reference",
        "",
        "Every public function and class of pycmore. Import each one from `pycmore`. "
        "[Files from Python](../guides/files.md) shows how they work together.",
        "",
        "In 0.1, only the names in `pycmore.__all__` are stable. If a release renames or "
        "removes one, the changelog lists it under Breaking changes.",
        "",
        "## Pages",
        "",
    ]
    for page in PAGES:
        names = ", ".join(f"`{symbol}`" for symbol in page.symbols)
        lines.append(f"- [{page.title}](api/{page.slug}.md): {names}")
    return _write_text(output_dir, Path("reference/index.md"), "\n".join(lines))


def generate(output_dir: Path = DOCS_DIR) -> tuple[Path, ...]:
    """Write the reference pages under *output_dir* and return their paths."""
    _validate_manifest()
    reference_dir = output_dir / "reference"
    if reference_dir.exists():
        shutil.rmtree(reference_dir)
    return (*(_write_reference_page(page, output_dir) for page in PAGES), _write_index(output_dir))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DOCS_DIR,
        help="Documentation source directory to receive generated files",
    )
    args = parser.parse_args()
    paths = generate(args.output_dir.resolve())
    print(f"Generated {len(paths)} API reference page(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
