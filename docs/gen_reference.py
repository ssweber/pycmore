"""Generate the API reference pages for the pycmore documentation build."""

from __future__ import annotations

import argparse
import inspect
import re
import shutil
import warnings
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from importlib import import_module
from pathlib import Path
from typing import Any

PACKAGE = "pycmore"
SCREENS = "pycmore.screens"
DOCS_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class ReferencePage:
    slug: str
    title: str
    summary: str
    symbols: tuple[str, ...]
    package: str = PACKAGE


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
            "LANGUAGE_COUNT",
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


def _screen_pages() -> tuple[ReferencePage, ReferencePage]:
    """Return the page of the names in ``pycmore.screens``, and the page of the settings."""
    module = import_module(SCREENS)
    names = tuple(sorted(module.__all__, key=str.islower, reverse=True))  # The functions first.
    return (
        ReferencePage("screens", "Screens API", inspect.getdoc(module) or "", names, SCREENS),
        ReferencePage("screen-settings", "Screen settings API", _settings_tables(), (), SCREENS),
    )


def _is_enum(value: object) -> bool:
    return isinstance(value, type) and issubclass(value, Enum)


def _decided(function: str) -> set[str]:
    """Return the settings that *function* always refuses, because an argument decides them."""
    module = import_module(SCREENS)
    call = getattr(module, function)
    settings = [
        prop.path for prop in import_module("pycmore.ea9._calls").KINDS[function].cls.SETTINGS
    ]
    sample: dict[str, Any] = {"tag": "A", "feedback": "B", "limits": (0, 9), "values": {"A": 1}}
    sample |= {"step": 1, "to": 1, "language": 1, "sheet": "A", "recipes": {"A": {"A": 1}}}
    parameters = inspect.signature(call).parameters.values()
    needed = [p for p in parameters if p.default is p.empty and p.kind is not p.VAR_KEYWORD]
    texts = ["x" for p in needed if p.kind is not p.KEYWORD_ONLY]
    options = {p.name: sample[p.name] for p in needed if p.kind is p.KEYWORD_ONLY}
    # An optional tag can decide other settings than a call without it.
    calls = [options]
    if any(p.name == "tag" and p not in needed for p in parameters):
        calls.append({**options, "tag": "A"})
    if any(p.name == "tags" for p in parameters):
        calls = [{"tag": "A", "states": {1: "x", 2: "y"}}, {"tags": {"A": "x", "B": "y"}}]
    found = []
    for arguments in calls:
        try:
            with warnings.catch_warnings(), module.panel(module.PANEL_7IN), module.screen(1):
                warnings.simplefilter("ignore")
                call(*texts, settings=dict.fromkeys(settings), **arguments)
        except module.LayoutError as error:
            pattern = r"settings\['([^']+)'\] sets a field that \w+= decides"
            found.append(set(re.findall(pattern, str(error))))
    return set.intersection(*found)


def _color_table() -> list[str]:
    """Return the colors 0 to 127 as an HTML table, with the number of each in its color."""
    palette = import_module("pycmore.ea9._palette")
    small = "min-width:0;padding:.6em"  # All 16 columns then fit on the page.
    cells = [
        f'<td style="background:#{color};color:#{palette.PALETTE[text]};{small}">{number}</td>'
        for number, color in enumerate(palette.PALETTE)
        for text in [max(0, 15, key=lambda other: palette.contrast(other, number))]
    ]
    rows = ["<tr>" + "".join(cells[n : n + 16]) + "</tr>" for n in range(0, len(cells), 16)]
    return ["<table>", *rows, "</table>"]


def _settings_tables() -> str:
    """Return a table for each function of ``pycmore.screens`` that accepts ``settings=``."""
    import_module(SCREENS)  # It fills `KINDS`.
    kinds = import_module("pycmore.ea9._calls").KINDS
    schema, fonts = import_module("pycmore.ea9._schema"), import_module("pycmore.ea9._fonts")
    lines = [
        "The settings that `settings=` of each function accepts, and the values of each. "
        "They can still change in any release. [Screens from Python]"
        "(../../guides/screens.md#settings-without-an-argument) has an example.",
        "",
        "If you pass an argument that sets the same thing, pycmore refuses the setting and names "
        "the argument. The tables leave out a setting that an argument always decides.",
        "",
        'Write a word as it is here, in quotes and in small letters: `settings={"sound": "beep"}`.',
        "",
        "pycmore cannot set a password. Set it in C-more after the import.",
        "",
        "## Colors",
        "",
        "A setting for a color takes one of these numbers. CM5 panels and the C-more Micro "
        "EA3-T4CL have the same numbers. Tests compared some of the colors, and not all 128, with "
        "those in the programming software. Nobody has compared them on a panel.",
        "",
        *_color_table(),
        "",
        "## Frames",
        "",
        f"The setting `frame` takes one of these names: {_quoted(schema.FRAMES)}. "
        "[The frames](../../guides/screens.md#the-frames) describes them.",
        "",
        "## Fill effects",
        "",
        "A setting that ends in `back_effect` says how the back color fills its area. It takes one of "
        f"these words: {_quoted(schema.words(schema.FillEffect))}.",
        "",
        "## Fonts",
        "",
        'Pass the name of a font to `Font`, as in `Font("Verdana", 24)`.',
        "",
        f"- EA9 and CM5 panels: {_quoted(fonts.EA9_FONTS.text)}.",
        f"- C-more Micro: {_quoted(fonts.MICRO_FONTS.text)}.",
        "",
        "The name of a KOYO font says how many pixels wide and high each character is. The digits of a "
        "DSEG7 font look like those of a display with 7 segments, and those of a DSEG14 font like those "
        "of a display with 14 segments.",
    ]
    for function in sorted(kinds):
        left_out = {"name", "password", *_decided(function)}
        lines += ["", f"## Settings of {function}", "", "| Setting | Values |", "|---|---|"]
        props = [prop for prop in kinds[function].cls.SETTINGS if prop.path not in left_out]
        lines += [f"| `{prop.path}` | {_values(prop.rule)} |" for prop in props]
        # What the words of each setting are about. Several settings can have the same words.
        paths: dict[Any, list[str]] = {}
        for prop in props:
            enum = getattr(getattr(prop.rule, "rule", prop.rule), "enum", None)
            if enum is not None and enum not in (schema.Frame, schema.FillEffect):
                paths.setdefault(enum, []).append(f"`{prop.path}`")
        notes = [f"- {', '.join(paths[enum])}: {' '.join(enum.__doc__.split())}" for enum in paths]
        action = f"[`ActionName`](screens.md#{SCREENS}.ActionName)"
        lines += ["", *(note.replace("`ActionName`", action) for note in notes)]
    return "\n".join(lines)


def _quoted(names: Iterable[str]) -> str:
    return ", ".join(f'`"{name}"`' for name in names)


def _values(rule: Any) -> str:
    """Return the values that *rule* accepts. The long lists have their own section."""
    inner = getattr(rule, "rule", None)
    if inner is not None:
        return f"a tuple. Each value: {_values(inner)}"
    enum = getattr(rule, "enum", None)
    if enum is not None:
        sections = {
            "Frame": "[the name of a frame](#frames)",
            "FillEffect": "[a fill effect](#fill-effects)",
        }
        words = import_module("pycmore.ea9._schema").offered(enum)
        return sections.get(enum.__name__) or _quoted(words)
    named = {
        "TagRef": "the name of a tag",
        "FontRef": "a [`Font`](#fonts)",
        "PictureRef": "a picture",
    }
    if type(rule).__name__ in named:
        return named[type(rule).__name__]
    text = rule.accepts.removeprefix("It takes ").removesuffix(".")
    return text.removesuffix(", and False writes no property")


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
    package = import_module(page.package)
    for symbol in page.symbols:
        lines.append(f"::: {page.package}.{symbol}")
        value = getattr(package, symbol)
        if _is_enum(value):
            # The members of an enum have no docstrings. List them all the same.
            lines.extend(["    options:", "      show_if_no_docstring: true"])
        elif symbol == "Theme":
            # Its other methods are for pycmore itself.
            lines.extend(["    options:", "      members: [with_fonts]"])
        elif symbol in ("panel", "write_ea9", "write_micro"):
            # Their annotations name classes that are not public.
            lines.extend(["    options:", "      show_signature_annotations: false"])
        lines.append("")
    return _write_text(output_dir, Path("reference/api") / f"{page.slug}.md", "\n".join(lines))


def _write_index(output_dir: Path) -> Path:
    lines = [
        "# API Reference",
        "",
        "Every public function and class of pycmore. Import each one from `pycmore`, and those of "
        "the Screens API from `pycmore.screens`. "
        "[Files from Python](../guides/files.md) and "
        "[Screens from Python](../guides/screens.md) show how they work together.",
        "",
        "In 0.1, only the names in `pycmore.__all__` are stable. If a release renames or "
        "removes one, the changelog lists it under Breaking changes. `pycmore.screens` can still "
        "change in any release.",
        "",
        "## Pages",
        "",
    ]
    for page in (*PAGES, *_screen_pages()):
        names = ", ".join(f"`{symbol}`" for symbol in page.symbols)
        names = names or "the settings of each object on a screen, and their values"
        lines.append(f"- [{page.title}](api/{page.slug}.md): {names}")
    return _write_text(output_dir, Path("reference/index.md"), "\n".join(lines))


def generate(output_dir: Path = DOCS_DIR) -> tuple[Path, ...]:
    """Write the reference pages under *output_dir* and return their paths."""
    _validate_manifest()
    reference_dir = output_dir / "reference"
    if reference_dir.exists():
        shutil.rmtree(reference_dir)
    pages = (*PAGES, *_screen_pages())
    return (*(_write_reference_page(page, output_dir) for page in pages), _write_index(output_dir))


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
