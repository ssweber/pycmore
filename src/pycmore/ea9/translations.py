"""Check a Language Edit file against the screens before C-more imports it.

`language_report` finds the text of the screens that each row of the file names, and collects every
problem. `check_languages` returns only the problems, and `pycmore check-languages` prints the whole
report. `StyledObject.flaws_in` decides whether a translation fits, as it does for the warnings of a
panel.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zipfile import BadZipFile

from xlrd import XLRDError
from xlrd.compdoc import CompDocError

from .._common import without_embedded, word_list
from ..language import LanguageKey, LanguageRow, read_language_xls, text_limit
from ._draw import FontFlaw
from ._object import StyledObject, get_field, with_fields
from ._schema import LANGUAGES, any_length
from ._values import character_problem
from .kinds.shapes import Circle, Rectangle
from .kinds.texts import StaticText
from .objects import Screen, ScreenObject

if TYPE_CHECKING:
    from .build import Panel

_NAMED = 3  # The number of texts that a message names if it is about several.
_LONGEST = 60  # The characters of a text that a message shows.
_BAR = "ST_TitleBar"  # The name that `Screen` gives the title bar.
# C-more 9.03 can crash after an import that changes language 1 of these Key3. See docs/guides/translations.md.
_CRASHES = {"OffText", "OffTextArray", "TextArray"}
NOTES = frozenset({"row", "screen", "same"})
"""The kinds of `LanguageProblem` that can be right. The command does not fail because of them."""


@dataclass(frozen=True)
class LanguageProblem:
    """One thing that `check_languages` found. ``str(problem)`` is the sentence for the user.

    `kind` is one of these words:

    - `"fit"`: a translation does not fit, C-more breaks it inside a word, or it has too many
      characters for an import.
    - `"font"`: a translation has characters that the font of its object does not have.
    - `"object"`: the file has texts for an object that the screen does not have, or a translation of a
      state, a button or a line that the object does not have.
    - `"changed"`: language 1 of the file is not the text of the screens.
    - `"empty"`: a translation is empty.

    Three kinds are notes, because they are often right:

    - `"row"`: the file has no row for some texts of the screens. This is one problem for the whole file.
    - `"screen"`: the file has rows of screens that the caller does not have. This is one problem too.
    - `"same"`: some texts are the same as in language 1. This is one problem for each language.

    `screen` is the number of the screen, `object` the name of the object and `language` a number from 1
    to 9. Each is None if the problem is not about one of them.
    """

    message: str
    kind: str
    screen: int | None = None
    object: str | None = None
    language: int | None = None

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class LanguageReport:
    """What `language_report` found, and what it looked at."""

    problems: tuple[LanguageProblem, ...]
    languages: tuple[int, ...]
    """The languages from 2 to 9 that have a translation."""
    texts: int
    """The number of texts that are both in the screens and in the file."""
    messages: int
    """The number of rows of messages, alarms and message boxes. pycmore does not check them."""
    other_screens: Mapping[str, int]
    """The number of rows of each screen that the file has and the caller does not."""


@dataclass
class _Found:
    """One text of the screens, with its rows in the file. A selector can have two rows for one text."""

    screen: Screen
    obj: StyledObject
    path: str
    text: str
    rows: list[LanguageRow]


def _quoted(text: str) -> str:
    text = " ".join(text.split())
    return repr(text if len(text) <= _LONGEST else f"{text[: _LONGEST - 3]}...")


def _about(screen: Screen, name: str | None = None, language: int | None = None) -> str:
    """Return the start of a message, such as ``Screen 1 "Pumps", PB_Start, language 2``."""
    where = (
        f'Screen {screen.number} "{screen.title}"' if screen.title else f"Screen {screen.number}"
    )
    parts = [where, name or "", f"language {language}" if language else ""]
    return ", ".join(filter(None, parts))


def _listed(texts: Iterable[str]) -> str:
    """Return the first texts of *texts* in quotes, such as ``'OK', 'P1' and 4 more``."""
    texts = list(dict.fromkeys(texts))
    shown, more = [_quoted(text) for text in texts[:_NAMED]], len(texts) - _NAMED
    if more > 0:
        shown.append(f"{more} more")
    return word_list(shown)


def _counted(texts: Iterable[str]) -> str:
    """Return the number of different texts in *texts*, such as "2 texts"."""
    count = len(set(texts))
    return f"{count} text{'s' * (count > 1)}"


def _plain(text: str) -> str:
    """Return *text* for a comparison. C-more and Excel can write a line break in two ways."""
    return text.replace("\r\n", "\n").replace("\r", "\n") if text.strip() else ""


def _name(obj: ScreenObject) -> str:
    return obj.name if isinstance(obj, StyledObject) else obj.record.name or ""


def _titles(screens: Iterable[Screen]) -> dict[str, Screen]:
    """Return the screen that each Key1 of Language Edit names.

    C-more writes the number before the title if two screens of the project have one title. The project
    can have more screens than *screens*, so both forms are here.
    """
    screens = list(screens)
    count = Counter(screen.title for screen in screens)
    found = {screen.title: screen for screen in screens if count[screen.title] == 1}
    return found | {f"{screen.number}:{screen.title}": screen for screen in screens}


def _flaws(obj: StyledObject, texts: Mapping[str, str], way: str | None) -> list[str]:
    """Return what does not fit in *obj* if it has *texts*, which has a text for each path."""
    values: dict[str, Any] = {}
    for path, text in texts.items():
        field, _, index = path.rstrip("]").partition("[")
        # An Excel cell can have a character that the file of the screens cannot, such as a tab.
        text = "".join(" " if c == "\t" or character_problem(c) else c for c in text)
        if index:
            several = values.setdefault(field, list(get_field(obj, field)))
            several[int(index)] = text
        else:
            values[field] = text
    values = {path: tuple(v) if isinstance(v, list) else v for path, v in values.items()}
    with any_length():
        changed = with_fields(obj, values)
        found = [changed.flaws_in(state, micro=False, way=way) for state in obj.states()]
    return list(dict.fromkeys(flaw for flaws in found for flaw in flaws))


def _is_group_label(screen: Screen, obj: StyledObject) -> bool:
    """Return whether *obj* is the label of a `group`, which comes just after the panel of the group."""
    objects = [None, *screen.objects]
    before = objects[objects.index(obj) - 1]
    if not isinstance(obj, StaticText) or not isinstance(before, Rectangle):
        return False
    return before.name.startswith("GR_") and before.surface(obj.rect) is not None


def _shown_problems(texts: list[_Found], language: int) -> Iterator[LanguageProblem]:
    """Yield a problem for each translation of one object that C-more does not show whole."""
    # `build` reads `pycmore.toml` if a caller opens a panel. This needs only the text.
    from .build import GROUP_WAY

    screen, obj = texts[0].screen, texts[0].obj
    first = {each.path: each.text for each in texts}
    bars = [o.rect for o in screen.objects if isinstance(o, StyledObject) and o.name == _BAR]
    size, way = f"The object is {obj.rect.width} x {obj.rect.height} pixels. ", None
    if any(obj.rect.bottom <= bar.bottom for bar in bars):
        way = "Use a shorter translation"
    elif _is_group_label(screen, obj):
        size, way = "", GROUP_WAY
    known: set[str] = {flaw for _, flaw in obj.text_flaws(micro=False, way=way)}
    for turn in range(max(len(each.rows) for each in texts)):
        new = {}
        for each in texts:
            text = each.rows[min(turn, len(each.rows) - 1)].texts[language - 1]
            if _plain(text) and _plain(text) != _plain(each.text):
                new[each.path] = text
        for flaw in _flaws(obj, first | new, way) if new else ():
            if flaw in known:
                continue
            known.add(flaw)
            # Name the translation that causes the flaw alone. If two cause it together, name one of them.
            path = next(
                (p for p in new if flaw in _flaws(obj, first | {p: new[p]}, way)), None
            ) or next(
                (p for p in new if flaw not in _flaws(obj, first | new | {p: first[p]}, way)),
                next(iter(new)),
            )
            font = isinstance(flaw, FontFlaw)
            says = (
                "has characters that its font does not have. " if font else f"does not fit. {size}"
            )
            yield LanguageProblem(
                f"{_about(screen, obj.name, language)}: {_quoted(new[path])} for {_quoted(first[path])} "
                f"{says}{flaw}",
                "font" if font else "fit",
                screen.number,
                obj.name,
                language,
            )


def _too_long(found: Iterable[_Found], languages: Iterable[int]) -> Iterator[LanguageProblem]:
    """Yield a problem for each translation with more characters than C-more imports."""
    for each in found:
        for row in each.rows:
            limit = text_limit(row)
            for language in languages:
                text = row.texts[language - 1]
                count = len(without_embedded(text))
                if limit is not None and count > limit:
                    yield LanguageProblem(
                        f"{_about(each.screen, each.obj.name, language)}: {_quoted(text)} for "
                        f"{_quoted(each.text)} has {count} characters. C-more imports at most {limit} for "
                        "this text, and refuses the row. Use a shorter translation.",
                        "fit",
                        each.screen.number,
                        each.obj.name,
                        language,
                    )


def _changed(found: Iterable[_Found]) -> Iterator[LanguageProblem]:
    """Yield a problem for each text whose language 1 is another one in the file."""
    changed: dict[tuple[int, str, str, str], tuple[_Found, bool]] = {}
    for each in found:
        for row in each.rows:
            if (text := _plain(row.texts[0])) != _plain(each.text):
                # The OffText of a selector with `off=` is the text of its first button. It was safe in a test.
                first_button = row.key.index is None and each.path.endswith("]")
                crashes = row.key.property in _CRASHES and not first_button
                crashes = crashes or isinstance(each.obj, Rectangle)
                # A button can have one text for on and off. That is one problem.
                key = (each.screen.number, each.obj.name, each.text, text)
                changed[key] = (each, crashes or changed.get(key, (each, False))[1])
    for (number, name, old, text), (each, crashes) in changed.items():
        has = f"is {_quoted(text)}" if text else "is empty"
        had = _quoted(old) if _plain(old) else "empty"
        crash = " C-more 9.03 can crash after that." if crashes else ""
        yield LanguageProblem(
            f"{_about(each.screen, name, 1)}: the text {has} in the file and {had} in your code. An "
            f"import changes the text in C-more.{crash} Change your code, or put the text of your code into "
            "the file.",
            "changed",
            number,
            name,
            1,
        )


def _of_each(
    found: Iterable[_Found],
    languages: Iterable[int],
    kind: str,
    wrong: Callable[[str, str], bool],
    says: str,
) -> Iterator[LanguageProblem]:
    """Yield a problem of *kind* for each translation that is *wrong*, with *says* as its message."""
    for each in found:
        for language in languages:
            for text in (row.texts[language - 1] for row in each.rows):
                if wrong(text, each.text):
                    said = says.format(text=_quoted(text), first=_quoted(each.text))
                    message = f"{_about(each.screen, each.obj.name, language)}: {said}"
                    number, name = each.screen.number, each.obj.name
                    yield LanguageProblem(message, kind, number, name, language)


def _is_translated(row: LanguageRow, language: int, first: str) -> bool:
    """Return whether *row* has a translation. *first* is its text in the screens.

    The file can have another text in language 1. The other languages then still have *first*.
    """
    return _plain(row.texts[language - 1]) not in ("", _plain(row.texts[0]), _plain(first))


def _is_gone(obj: StyledObject, path: str) -> bool:
    """Return whether *path* names one of several texts of *obj*, and the object has fewer of them."""
    field, _, index = path.rstrip("]").partition("[")
    return bool(index) and int(index) >= len(getattr(obj, field, None) or ())


def language_report(
    screens: Iterable[Screen],
    texts: str | Path | Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow],
) -> LanguageReport:
    """Compare *texts* with *screens*. `check_languages` describes the arguments."""
    pages = tuple(screens)
    if any(page.panel is not None and page.panel.micro for page in pages):
        raise ValueError(MICRO)
    if isinstance(texts, (str, Path)):
        try:
            texts = read_language_xls(texts)
        except (XLRDError, CompDocError, BadZipFile) as error:
            raise ValueError(
                f"{Path(texts).name} is not an .xls file, or it is damaged. If you saved it in Excel, save it "
                "again with the type Excel 97-2003 Workbook (*.xls)."
            ) from error
    rows = list(texts.values() if isinstance(texts, Mapping) else texts)

    titles = _titles(pages)
    objects = {(page.number, _name(obj)): obj for page in pages for obj in page.objects}
    found: dict[tuple[int, str, str], _Found] = {}
    for page in pages:
        for obj in page.objects:
            if isinstance(obj, StyledObject):
                for path, text in obj.seen_texts().items():
                    found[page.number, obj.name, path] = _Found(page, obj, path, text, [])

    problems: list[LanguageProblem] = []
    others: Counter[str] = Counter()
    unknown: dict[tuple[int, str], None] = {}  # In the order of the file.
    # The texts of the file that an object had, such as those of a state.
    gone: dict[tuple[int, str], list[str]] = {}
    # The rows with a text that an operator sees, and the first text of each in the screens.
    seen: list[tuple[LanguageRow, str]] = []
    messages = 0
    for row in rows:
        if row.kind != "object":
            messages += 1
            seen.append((row, row.texts[0]))
            continue
        page = titles.get(row.key.screen)
        if page is None:
            others[row.key.screen] += 1
            continue
        obj = objects.get((page.number, row.key.name))
        if obj is None:
            if any(map(_plain, row.texts)):
                unknown[page.number, row.key.name] = None
            continue
        if not isinstance(obj, StyledObject):
            continue
        path = obj.language_path(row.key.property, row.key.index)
        if path is None:
            continue
        place = page.number, row.key.name, path
        if isinstance(obj, Rectangle | Circle) and row.key.property == "Text":
            # pycmore writes no text on a shape, but C-more exports and imports one.
            found[place] = _Found(page, obj, path, "", [])
        if text := found.get(place):
            text.rows.append(row)
            seen.append((row, text.text))
        elif _is_gone(obj, path) and any(
            _is_translated(row, number, row.texts[0]) for number in range(2, LANGUAGES + 1)
        ):
            gone.setdefault(place[:2], []).append(row.texts[0])
    languages = tuple(
        number
        for number in range(2, LANGUAGES + 1)
        if any(_is_translated(row, number, first) for row, first in seen)
    )

    matched = [each for each in found.values() if each.rows]
    visible = [each for each in matched if _plain(each.text)]
    by_object: dict[tuple[int, str], list[_Found]] = {}
    for each in visible:
        by_object.setdefault((each.screen.number, each.obj.name), []).append(each)
    for each in by_object.values():
        for language in languages:
            problems += _shown_problems(each, language)
    problems += _too_long(visible, languages)
    numbers = {page.number: page for page in pages}
    for number, name in unknown:
        problems.append(
            LanguageProblem(
                f"{_about(numbers[number], name)}: the file has texts for it, and your code has no object with "
                f"this name. If you changed its name or its text in your code, add name={name!r} there. "
                "Otherwise C-more loses the translation when you import the screens.",
                "object",
                number,
                name,
            )
        )
    for (number, name), texts_gone in gone.items():
        problems.append(
            LanguageProblem(
                f"{_about(numbers[number], name)}: the file has a translation of {_listed(texts_gone)}, and "
                "the object in your code has fewer texts. If you removed a state, a button or a line, delete "
                "its rows from the file.",
                "object",
                number,
                name,
            )
        )
    problems += _changed(matched)
    problems += _of_each(
        visible,
        languages,
        "empty",
        lambda text, _: not _plain(text),
        "the text is empty. Write the translation of {first}.",
    )
    missing = [each.text for each in found.values() if not each.rows and _plain(each.text)]
    if missing:
        them = "it" if len(set(missing)) == 1 else "them"
        problems.append(
            LanguageProblem(
                f"The file has no row for {_counted(missing)} of your screens: {_listed(missing)}. An import "
                f"does not change {them}. To translate {them} too, export Language Edit from C-more again.",
                "row",
            )
        )
    if others:
        count = others.total()
        problems.append(
            LanguageProblem(
                f"Not checked: {count} row{'s' * (count > 1)} of screens that your code does not have: "
                f"{_listed(others)}. If you changed the title of a screen in your code, change it in the file "
                "too, in the column Key1.",
                "screen",
            )
        )
    for language in languages:
        same = [
            each.text
            for each in visible
            if any(char.isalpha() for char in each.text)
            and all(row.texts[language - 1].strip() for row in each.rows)
            and not any(_is_translated(row, language, each.text) for row in each.rows)
        ]
        if same:
            are = "is" if len(set(same)) == 1 else "are"
            problems.append(
                LanguageProblem(
                    f"Language {language}: {_counted(same)} {are} the same as in language 1: {_listed(same)}. Check "
                    "whether the translation is missing.",
                    "same",
                    language=language,
                )
            )
    # A button can have the same text for on and off, which gives the same problem twice.
    return LanguageReport(
        tuple(dict.fromkeys(problems)), languages, len(visible), messages, dict(others)
    )


MICRO = (
    "C-more Micro has no Language Edit, so it has no such file. pycmore cannot check its screens."
)
"""What a check says about the screens of a C-more Micro."""


def check_languages(
    screens: Panel | Iterable[Screen],
    texts: str | Path | Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow],
) -> list[LanguageProblem]:
    """Return what is wrong with the translations in a Language Edit file, the most important first.

    Call it before you import the file into C-more. *screens* is the panel or a list of finished screens,
    such as ``[*hmi.screens, *other.screens]``. *texts* is the path of the `.xls` file or the rows that
    `read_language_xls` returned. The function needs no C-more and changes nothing.

        for problem in check_languages(hmi, "texts.xls"):
            print(problem)

    `LanguageProblem` lists the kinds of problems. pycmore writes your text in all nine languages, so many
    texts are the same as in language 1. For each language, one problem says how many. If all texts of a
    language are the same, the function says nothing about that language.

    The function leaves out the rows of messages and alarms, and those of screens that *screens* does not
    have.

    Raises:
        LayoutError: The block of the panel is still open.
        TypeError: *screens* is not a panel or a list of finished screens.
        ValueError: Two screens have the same number, the file is not a Language Edit file, or the
            screens are for a C-more Micro, which has no Language Edit.
    """
    # `build` reads `pycmore.toml`. `pycmore check-languages` does not need it.
    from .build import screens_by_number

    pages = screens_by_number(screens, "check_languages")
    return list(language_report(pages.values(), texts).problems)
