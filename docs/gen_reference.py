"""Generate the API reference pages for the pycmore documentation build."""

from __future__ import annotations

import argparse
import inspect
import json
import os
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

# What the EA9 editor of C-more calls the settings of each type, read from the editor.
EDITOR_NAMES = DOCS_DIR.parent / "devtools" / "ea9_settings.json"

# What C-more calls the object of each function, in the EA9 editor and in C-more 9.03. The table
# "Object Conversion Reference" in the help of C-more 9.03 has both names.
OBJECTS = {
    "alarm_list": ("Alarm List", "Alarm List"),
    "bar": ("Bar/Circle Meter", "Bar/Circle Meter"),
    "box": ("Rectangle", "Polygon"),
    "brightness": ("Adjust Display", "System Control"),
    "button": ("Pushbutton", "Button/Indicator"),
    "circle": ("Circle", "Circle"),
    "clock": ("Digital Clock", "Clock"),
    "gauge": ("Analog Meter", "Analog Meter"),
    "lamp": ("Indicator Light", "Button/Indicator"),
    "language_button": ("Set Language", "System Control"),
    "line": ("Line", "Line"),
    "numeric_display": ("Numeric Display", "Numeric Entry/Display"),
    "numeric_entry": ("Numeric Entry", "Numeric Entry/Display"),
    "picture": ("Static Bitmap", "Image"),
    "picture_button": ("Bitmap Button", "Button/Indicator"),
    "qr": ("QR", "QR"),
    "recipe_button": ("Recipe", "Recipe"),
    "recipe_table_button": ("Call Recipe", "Recipe"),
    "screen_button": ("Screen Change Pushbutton", "Screen Change"),
    "screen_list": ("Screen Selector", "Screen Change"),
    "selector": ("Radio Button", "Multi-Button/Indicator"),
    "slider": ("Slider", "Slider"),
    "switch": ("Switch", "Button/Indicator"),
    "system_button": ("Activate Screen Saver", "System Control"),
    "text": ("Static Text", "Static Text"),
    "text_display": ("Dynamic Text", "Text Entry/Display"),
    "text_entry": ("Text Entry", "Text Entry/Display"),
    "text_lookup": ("Lookup Text", "Message Display"),
    "thumbwheel": ("Thumbwheel", "Thumbwheel"),
    "trend": ("Line Trend Graph", "Line Chart"),
    "up_down": ("Increment/Decrement Value", "Increment/Decrement Value"),
    "valve": ("Valve Indicator", "Tri-State Indicator"),
    "volume": ("Volume Control", "System Control"),
}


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
        title="PLC API",
        summary=(
            "A CLICK, a Productivity or a Do-more, and the tags with an address in it. For a CLICK, `tag` and "
            "`read_nicknames` need the `click` extra."
        ),
        symbols=("Device",),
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
    # `Panel`, `Screen` and `Popup` come first, then the functions, and then the other names.
    blocks = ("Panel", "Screen", "Popup")
    others = sorted({*module.__all__} - {*blocks}, key=module.__all__.index)
    names = (*blocks, *sorted(others, key=str.islower, reverse=True))
    return (
        ReferencePage("screens", "Screens API", inspect.getdoc(module) or "", names, SCREENS),
        ReferencePage("screen-settings", "Screen settings API", _settings_tables(), (), SCREENS),
    )


def _is_enum(value: object) -> bool:
    return isinstance(value, type) and issubclass(value, Enum)


# What a function refuses, although no argument decides it, unless the value changes nothing.
REFUSED = {
    "alarm_list": {"count.text_color", "count.back_color"},
    "circle": {"angle"},
    "line": {"angle"},
    "screen_list": {"rollover"},
    "switch": {"action", "release_delay"},
    "text_display": {"object_style"},
}


# What the EA9 editor calls the other type of each function with several `Kind.classes`, and why the table has
# the settings of both.
_FORMS = {
    "button": " With `lamp=`, the EA9 editor calls it Indicator Button. The table is for both.",
    "picture": (
        " A picture with a tag is another object there. The table has the settings of all forms of "
        "`picture`, and each form accepts only some of them."
    ),
    "lamp": (
        " With one of the drawings as `look=`, it is the Graphic Indicator Light of C-more Micro. The table has "
        "the settings of both, and a drawing accepts only some of them."
    ),
    "clock": (
        ' With `look="analog"`, it is an Analog Clock there. The table has the settings of both, and each '
        "look accepts only its own."
    ),
    "system_button": (
        ' With `action="hour_up"` or `"hour_down"`, it is an Increment/Decrement Hour there, which is '
        "always a rectangle."
    ),
    "selector": (
        " With `off=`, it is a Tri-State Switch in the EA9 editor. The table has the settings of both "
        "objects, and each accepts only some of them. With `off=`, `font` and `alignment` are those of "
        "all buttons."
    ),
    "text_display": (
        " With `on=` and `off=`, it is an Indicator Light in the EA9 editor and a Button/Indicator in "
        "C-more 9.03. With `states=`, it is a Multi-State Text Indicator and a Message Display. The table "
        "has the settings of all forms, and each form accepts only some of them."
    ),
}


def accepted(function: str) -> dict[str, Any]:
    """Return the settings that *function* accepts in one of its forms, by name."""
    module = import_module(SCREENS)
    call, kind = getattr(module, function), import_module("pycmore.ea9._calls").KINDS[function]
    settings: dict[str, Any] = {}
    for cls in kind.classes:
        # The settings of `Kind.cls` come first, and each other type adds those that only it has.
        settings = {**settings, **kind.settings(cls), **settings}
    sample: dict[str, Any] = {"tag": "A", "limits": (0, 9), "values": {"A": 1}}
    sample |= {
        "step": 1,
        "to": (1,) if function == "screen_list" else 1,
        "language": 1,
        "sheet": "A",
        "action": "screen_off",
        "recipes": {"A": {"A": 1}},
    }
    parameters = inspect.signature(call).parameters.values()
    needed = [p for p in parameters if p.default is p.empty and p.kind is not p.VAR_KEYWORD]
    texts = ["x" for p in needed if p.kind is not p.KEYWORD_ONLY]
    options = {p.name: sample[p.name] for p in needed if p.kind is p.KEYWORD_ONLY}
    # An optional tag can decide other settings than a call without it.
    calls = [options]
    if any(p.name == "tag" and p not in needed for p in parameters):
        calls.append({**options, "tag": "A"})
    if any(p.name == "tags" for p in parameters):
        one = {"tag": "A", "states": {1: "x", 2: "y"}} if function == "selector" else {"tag": "A"}
        calls = [{**options, **one}, {**options, "tags": {"A": "x", "B": "y"}}]
    if function == "button":
        calls.append({**options, "lamp": "B"})
    if function == "selector":
        calls.append({"tags": {"A": "x", "B": "y"}, "off": "z"})
    if function == "picture":
        # The file does not exist. pycmore reports that and still checks the settings.
        still, tagged = {"file": "a.png"}, {"tag": "A"}
        calls = [still, {**still, "visible": "A"}, {**tagged, "on": "a.png", "off": "a.png"}]
        calls.append({**tagged, "states": {1: "a.png"}})
    if function == "text_display":
        tagged = {"tag": "A"}
        calls = [tagged, {**tagged, "on": "x", "off": "y"}, {**tagged, "states": {1: "x"}}]
    if function == "picture_button":
        calls = [{**options, "file": "a.png"}, {**options, "on": "a.png", "off": "a.png"}]
    if function == "system_button":
        calls.append({"action": "hour_up"})
    if kind.looks is not None:
        # A word can decide other settings, or add another type of object.
        calls += [{**options, "look": look.name.lower()} for look in kind.looks.enum or ()]
    found = []
    for arguments in calls:
        try:
            with warnings.catch_warnings(), module.Panel(module.PANEL_7IN), module.Screen(1):
                warnings.simplefilter("ignore")
                call(*texts, settings=dict.fromkeys(settings), **arguments)
        except module.LayoutError as error:
            pattern = r"settings\['([^']+)'\] (?:sets a field that \w+= decides|is not a setting)"
            found.append(set(re.findall(pattern, str(error))))
    left_out = {"name", "password", *REFUSED.get(function, ()), *set.intersection(*found)}
    return {name: setting for name, setting in settings.items() if name not in left_out}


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


def _editor_names(cls: type) -> dict[int, str]:
    """Return what the EA9 editor calls each setting of a *cls*, by the ID of the setting."""
    kinds = json.loads(EDITOR_NAMES.read_text(encoding="utf-8"))["kinds"]
    found = {}
    # The EA9 editor does not have the lamp with a drawing of C-more Micro.
    for setting in kinds.get(cls.__name__, {"settings": []})["settings"]:
        names = list(dict.fromkeys(node["path"] for node in setting["nodes"]))
        if len(names) > 2:  # One setting for several places. Take the group that has them all.
            names = [os.path.commonpath(names).replace(os.sep, "/")]
        # The editor shows the name and the size of a font in two places. The first is the name.
        found[setting["id"]] = names[0] if names else ""
    return found


def _editor_name(setting: Any, names: dict[int, str]) -> str:
    """Return what the EA9 editor calls *setting*. A `look` that chooses the type of the object has no name."""
    return names.get(setting.props[0].id, "") if setting.props else ""


def _settings_tables() -> str:
    """Return a table for each function of ``pycmore.screens`` that accepts ``settings=``."""
    import_module(SCREENS)  # It fills `KINDS`.
    kinds = import_module("pycmore.ea9._calls").KINDS
    schema, fonts = import_module("pycmore.ea9._schema"), import_module("pycmore.ea9._fonts")
    arguments = [n for n in schema.OPTIONS if any(n in kind.arguments for kind in kinds.values())]
    lines = [
        "The settings that `settings=` of each function accepts, and the values of each. "
        "They can still change in any release. [Other settings]"
        "(../../guides/screens-objects.md#other-settings) has an example.",
        "",
        "If you pass an argument that sets the same thing, pycmore refuses the setting and names "
        "the argument. The tables leave out a setting that the function always refuses.",
        "",
        f"These settings are arguments too: {', '.join(f'`{name}`' for name in arguments)}. "
        'For example, `look="lever_up"` does the same as `settings={"look": "lever_up"}`. A function '
        "has the argument if its table has the setting. None in `settings=` is C-more's own default.",
        "",
        'The column "C-more" shows what the EA9 editor (C-more 6.80) calls the setting, with its group '
        "in front. An empty cell means that pycmore has no record of the name.",
        "",
        'Write a word as it is here, in quotes and in small letters: `settings={"sound": "beep"}`.',
        "",
        "pycmore cannot set the password of an object. Pass `password=` to `Screen`, or set the password in C-more "
        "after the import.",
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
        "[The frames](../../guides/screens-look.md#the-frames) describes them.",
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
        "C-more shows an empty box for a character that the font does not have, and pycmore warns about it "
        "on EA9 and CM5 panels. These fonts have the characters:",
        "",
        *_font_characters(),
        "",
        "The name of a KOYO font says how many pixels wide and high each character is. The digits of a "
        "DSEG7 font look like those of a display with 7 segments, and those of a DSEG14 font like those "
        "of a display with 14 segments.",
    ]
    for function in sorted(kinds):
        ea9, cm5 = OBJECTS[function]
        called = f"C-more calls this object {ea9}."
        if cm5 != ea9:
            called = f"The EA9 editor calls this object {ea9}, and C-more 9.03 calls it {cm5}."
        called += _FORMS.get(function, "")
        lines += ["", f"## Settings of {function}", "", called, ""]
        lines += ["| Setting | C-more | Values |", "|---|---|---|"]
        settings = accepted(function).values()
        names = {
            n: name for cls in kinds[function].classes for n, name in _editor_names(cls).items()
        }
        lines += [
            f"| `{setting.name}` | {_editor_name(setting, names)} | {_values(setting.rule)} |"
            for setting in settings
        ]
        # What the words of each setting are about. Several settings can have the same words.
        paths: dict[Any, list[str]] = {}
        for setting in settings:
            enum = getattr(getattr(setting.rule, "rule", setting.rule), "enum", None)
            if enum is not None and enum not in (schema.Frame, schema.FillEffect):
                paths.setdefault(enum, []).append(f"`{setting.name}`")
        notes = [f"- {', '.join(paths[enum])}: {' '.join(enum.__doc__.split())}" for enum in paths]
        lines += ["", *notes]
    return "\n".join(lines)


# A character for each group of characters that only some fonts have.
_GROUPS = {
    "Western and Central European languages": "éł",
    "Greek and Cyrillic": "ωж",
    "Vietnamese": "ơộ",
    "Arrows and triangles, such as → and ▲": "→▲",
    "Hebrew": "א",
    "Arabic": "ع",
    "Thai": "ไ",
    "Chinese, Japanese and Korean": "始한",
}


def _font_characters() -> list[str]:
    """Return a table of the fonts that have each group of characters."""
    from pycmore.ea9 import _fonts as fonts

    lines = ["| Characters | Fonts |", "|---|---|"]
    for group, sample in _GROUPS.items():
        have = {
            bold: [
                name
                for name in fonts.EA9_FONTS.text
                if not fonts.missing_characters(fonts.Font(name, 12, bold=bold), sample)
            ]
            for bold in (False, True)
        }
        only_bold = [name for name in have[True] if name not in have[False]]
        # Each font has at least as many characters in bold.
        assert set(have[False]) <= set(have[True]), group
        words = [_quoted(have[False])] if have[False] else []
        if only_bold:
            words.append(f"with `bold=True`{' also' if words else ''} {_quoted(only_bold)}")
        lines.append(f"| {group} | {', '.join(words) or 'None'} |")
    return lines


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
        elif symbol == "Panel":
            # `size` and `warnings` are from its base, which is not public.
            lines.extend(
                ["    options:", "      inherited_members: true", "      show_bases: false"]
            )
        elif symbol in ("Screen", "Popup"):
            lines.extend(["    options:", "      show_bases: false"])
        elif symbol in ("write_ea9", "write_micro"):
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
        "Only the names in `pycmore.__all__` are stable. If a release renames or "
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
