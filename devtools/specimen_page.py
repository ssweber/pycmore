"""Write the specimen sheet of an object as an HTML file: each way that it can look, with the code below it.

    uv run python devtools/specimen_page.py button --out DIR
    uv run python devtools/specimen_page.py button --out DIR --run 9.03 6.80 4.51

The command writes two files that open without a server and have all pictures inside:

- `button.html` has the preview of pycmore and the pictures of the three simulators beside each other.
- `button-docs.html` has only the preview, with a word where a program lacks a variant or shows it in another way.

With `--run`, it first takes the pictures in the simulators of these programs. That needs Windows and the programs, and
it takes the C-more lock. The pictures stay in DIR, in `pictures`. Without `--run`, the page shows those of the last run.
If pycmore builds a variant in another way since then, for example with another color of the theme, the page says that it
has no picture.

The command returns 1 if it finds something wrong in the pictures, and lists it:

- After a run, it checks the new pictures with `specimens.problems`.
- With and without a run, it compares the place of each number with the preview. `Sheet.differs` needs a note about each
  number that is in another place.

After a run, it also lists the variants that look different in two of the programs, and says which of them have a note, or
a preview of their own for each program. Compare them with the previews, and say in `Sheet.differs` what the preview does
not show.

`specimens.py` says what is on a sheet.
"""

from __future__ import annotations

import argparse
import base64
import json
import shutil
import sys
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from html import escape
from itertools import combinations
from pathlib import Path

import specimens
from specimens import MARGIN, PROGRAMS, Lacks, Row, Sheet, Variant

from pycmore.ea9._schema import offered

_STYLE = """
:root { --pixel: 1px; color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0 auto; padding: 40px 32px 96px; max-width: 1720px; background: #fff; color: #1f2328;
  font: 14px/1.5 system-ui, "Segoe UI", sans-serif; }
h1 { margin: 0; font-size: 30px; line-height: 1.2; }
.lead { margin: 8px 0 0; max-width: 76ch; color: #59636e; }
nav { margin: 20px 0 0; display: flex; flex-wrap: wrap; gap: 20px; }
nav a { color: #0a58ca; text-decoration: none; }
nav a:hover { text-decoration: underline; }
section { margin-top: 56px; }
h2 { margin: 0; padding-bottom: 8px; font-size: 21px; border-bottom: 1px solid #d1d9e0; }
h3 { margin: 28px 0 14px; font-size: 14px; font-weight: 600; }
code { font: 12.5px/1.4 ui-monospace, Consolas, monospace; }
h3 code { font-size: 14px; }
.cards { display: flex; flex-wrap: wrap; gap: 24px 36px; align-items: flex-start; }
figure { margin: 0; }
.pictures { display: flex; gap: 10px; align-items: flex-start; }
.picture { display: grid; gap: 4px; justify-items: start; align-self: end; }
.picture img { display: block; image-rendering: pixelated;
  width: calc(var(--width) * var(--pixel)); height: calc(var(--height) * var(--pixel)); }
.name { font-size: 11px; line-height: 1.3; color: #818b98; }
.none { display: grid; place-content: center; text-align: center; font-size: 11px; line-height: 1.3; color: #818b98;
  border: 1px dashed #d1d9e0; width: calc(var(--width) * var(--pixel)); height: calc(var(--height) * var(--pixel)); }
.differs .name { color: #9a6700; font-weight: 600; }
.differs img { outline: 2px solid #d4a72c; outline-offset: 1px; }
figcaption { margin-top: 6px; width: 0; min-width: 100%; }
.test .picture { align-self: start; }
.docs figure { min-width: 250px; }
.words { margin: 20px 0 0; max-width: 110ch; color: #59636e; line-height: 1.9; }
.words span { margin-right: 18px; white-space: nowrap; }
.words code { color: #1f2328; }
.standard { white-space: nowrap; margin-left: 8px; font-size: 11px; color: #59636e; background: #eff2f5; border-radius: 8px;
  padding: 1px 7px; }
.note { margin: 2px 0 0; max-width: 62ch; font-size: 12px; line-height: 1.4; color: #59636e; }
.note b { font-weight: 600; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 4px 20px; margin: 16px 0 0; }
dd { margin: 0; color: #59636e; }
"""

# A pixel of a picture becomes one or more whole pixels of the monitor, also if Windows or the browser enlarges the page.
_SCRIPT = """
function fit() {
  const ratio = window.devicePixelRatio || 1;
  document.documentElement.style.setProperty("--pixel", Math.max(1, Math.round(ratio)) / ratio + "px");
}
fit();
window.addEventListener("resize", fit);
"""


@dataclass(frozen=True)
class Cell:
    """What the sheet shows for one program: its *pictures*, or a *word* if there are none."""

    name: str
    pictures: Sequence[str] = ()
    word: str = ""
    reason: str = ""
    differs: bool = False


def _svg(picture: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(picture.encode()).decode()


class Pictures:
    """The pictures that `specimen_pictures.save` wrote for *sheet* in *folder*."""

    def __init__(self, sheet: Sheet, folder: Path) -> None:
        self.sheet, self.folder = sheet, folder
        self._lists: dict[str, dict[str, dict[str, object]]] = {}
        for program in PROGRAMS:
            path = folder / program / specimens.LIST
            found = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            self._lists[program] = found

    def of(self, variant: Variant, program: str) -> list[bytes]:
        """Return the pictures of *variant*, or an empty list if there is none of what pycmore builds now."""
        entry = self._lists[program].get(variant.key)
        stamp = specimens.stamp(self.sheet.function, variant, program) if entry else None
        if entry is None or entry.get("stamp") != stamp:
            return []
        files = [f"{variant.key}{'.second' * n}.png" for n in range(int(str(entry["pictures"])))]
        return [(self.folder / program / file).read_bytes() for file in files]


def first_preview(sheet: Sheet, variant: Variant) -> tuple[str, str]:
    """Return the preview of *variant* for the first program that has it, and that program."""
    for program in PROGRAMS:
        try:
            return specimens.preview(sheet.function, variant, program), program
        except Lacks:
            continue
    raise ValueError(f"No program has the variant {variant.key}.")


def _own_preview(sheet: Sheet, variant: Variant, program: str) -> str | None:
    """Return the preview for *program*, if it has another look than that of `first_preview`, or None.

    Also return None if the preview only marks the object.
    """
    svg = specimens.preview(sheet.function, variant, program)
    first, _ = first_preview(sheet, variant)
    same = specimens.drawn(svg) == specimens.drawn(first)
    return None if same or specimens.not_drawn(svg) else svg


def _is_too_small(error: Lacks) -> bool:
    """Return whether the program has every setting of a variant, but pycmore refuses the object at its size."""
    return " pixels of height for the number, which needs " in str(error)


def _cells(sheet: Sheet, variant: Variant, pictures: Pictures | None) -> list[Cell]:
    """Return the cells of *variant*: the preview, and with *pictures* one for each program.

    If a program has another preview, there is a cell for that too.
    """
    svg, _ = first_preview(sheet, variant)
    label = "Preview" if pictures else ""
    if specimens.not_drawn(svg):
        label = "Only a mark"
    cells = [Cell(label, (_svg(svg),))]
    for program, (name, _, _) in specimens.programs(sheet).items():
        try:
            built = specimens.build(sheet.function, variant, program)
        except Lacks as error:
            if pictures:
                word = "pycmore refuses this size" if _is_too_small(error) else "does not have it"
                cells.append(Cell(name, word=word, reason=str(error)))
            continue
        if own := _own_preview(sheet, variant, program):
            cells.append(Cell(f"Preview for {name}", (_svg(own),)))
        if pictures is None:
            continue
        shown = pictures.of(variant, program)
        if not shown:
            cells.append(Cell(name, word="no picture yet"))
            continue
        links = [f"data:image/png;base64,{base64.b64encode(data).decode()}" for data in shown]
        label = f"{name}: {built.instead}" if built.instead else name
        cells.append(Cell(label, links, differs=program in sheet.differs.get(variant.key, {})))
    return cells


def _twin(row: Row, variant: Variant, program: str, pictures: Pictures) -> Variant | None:
    """Return the variant before *variant* in *row* that looks the same in the simulator of *program*, or None."""
    shown = pictures.of(variant, program)
    before = row.variants[: row.variants.index(variant)]
    same = (
        each
        for each in before
        if shown and each.all_numbers() == variant.all_numbers() and each.size == variant.size
    )
    return next((each for each in same if pictures.of(each, program) == shown), None)


_LACKS = "It does not have this."
_TOO_SMALL = "pycmore refuses this size, because the number needs more height."


def notes(
    sheet: Sheet, row: Row, variant: Variant, pictures: Pictures | None
) -> list[tuple[str, str]]:
    """Return the sentences below *variant*, each with the name of the program that it is about."""
    found, docs = [], pictures is None
    for program, (name, _, _) in specimens.programs(sheet).items():
        try:
            built = specimens.build(sheet.function, variant, program)
        except Lacks as error:
            if _is_too_small(error):
                found.append((name, _TOO_SMALL))
            elif docs:
                found.append((name, _LACKS))
            continue
        if built.instead and docs:
            found.append((name, f'"{built.instead}" instead'))
        if text := sheet.differs.get(variant.key, {}).get(program):
            found.append((name, text))
        elif specimens.is_standard(sheet, variant):
            continue
        elif pictures and not built.instead and (twin := _twin(row, variant, program, pictures)):
            found.append((name, f"It looks the same as {twin.caption}."))
    return _joined(found)


def _joined(found: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """Return the sentences of *found*, each one time, with all names that it is about."""
    names: dict[str, list[str]] = {}
    for name, text in found:
        names.setdefault(text, []).append(name)
    return [(", ".join(each), text) for text, each in names.items()]


def _card(sheet: Sheet, variant: Variant, row: Row, pictures: Pictures | None) -> str:
    width, height = (side + 2 * MARGIN for side in variant.size)
    out = [f'<figure id="{variant.key}" style="--width: {width}; --height: {height}">']
    out.append('<div class="pictures">')
    for cell in _cells(sheet, variant, pictures):
        out.append(f'<div class="picture{" differs" if cell.differs else ""}">')
        if cell.name:
            out.append(f'<span class="name">{escape(cell.name)}</span>')
        if cell.word:
            out.append(f'<div class="none" title="{escape(cell.reason)}">{escape(cell.word)}</div>')
        alt = escape(f"{cell.name} {variant.caption}".strip())
        out += [f'<img src="{link}" alt="{alt}">' for link in cell.pictures]
        out.append("</div>")
    out.append("</div>")
    chips = _states(sheet, variant)
    chips += ["standard"] if specimens.is_standard(sheet, variant) else []
    plain_words = not _is_code(variant.caption)
    text = escape(variant.caption)
    out.append(f"<figcaption>{text if plain_words else f'<code>{text}</code>'}")
    out += [f'<span class="standard">{chip}</span>' for chip in chips]
    for name, sentence in notes(sheet, row, variant, pictures):
        out.append(f'<p class="note"><b>{escape(name)}:</b> {escape(sentence)}</p>')
    out.append("</figcaption></figure>")
    return "\n".join(out)


def _states(sheet: Sheet, variant: Variant) -> list[str]:
    """Return what the picture of *variant* shows besides the code: the numbers of the tags, and a finger.

    The text at the top of the page has the numbers of the plain object, so leave them out.
    """
    usual = sheet.variant("plain").numbers
    found = [
        "the bit is on" if tag == specimens.BIT else f"{tag} is {number}"
        for tag, number in variant.numbers.items()
        if number != usual.get(tag)
    ]
    return found + ["a finger on it"] * (variant.finger is not None)


def _is_code(caption: str) -> bool:
    """Return whether *caption* is code, and not a few words."""
    return any(sign in caption for sign in '="(') and not caption.startswith("On a ")


_ROUNDED = (
    "C-more Micro rounds each color. So its gray and white surfaces have a slightly different tint than in the preview. "
    "Those pictures have no yellow frame for that."
)


def page(sheet: Sheet, pictures: Pictures | None = None) -> str:
    """Return the sheet as HTML. Without *pictures*, it is the version for the docs."""
    name = sheet.function
    if pictures:
        programs = ", ".join(f"{p.name} is {p.long}" for p in specimens.programs(sheet).values())
        lead = (
            f"Every way that a {name} can look, with the code for it. Each picture beside the preview comes from the "
            f"simulator: {programs}. A yellow frame means that the picture is not what the preview for that program "
            "shows, and a note says what differs. If the preview does not draw a setting, it only marks the object "
            "with a dashed magenta line."
        )
    else:
        lead = f"Every way that a {name} can look, with the code for it. The pictures are previews of pycmore."
    usual = sheet.variant("plain").numbers.items()
    lead += "".join(
        f" The tag {tag} has the number {number}, unless the picture says another one."
        for tag, number in usual
    )
    has = specimens.programs(sheet)
    lead += "".join(f" {p.long} has no {name}." for v, p in PROGRAMS.items() if v not in has)
    out = ["<!doctype html>", '<html lang="en">', '<meta charset="utf-8">']
    out += ['<meta name="viewport" content="width=device-width">', f"<title>{name}</title>"]
    out.append(f'<body class="{"test" if pictures else "docs"}">')
    out += [f"<style>{_STYLE}</style>", f"<h1>{name}</h1>"]
    remarks = [*sheet.remarks, *[_ROUNDED] * ("4.51" in has)] if pictures else []
    out += [f'<p class="lead">{escape(text)}</p>' for text in (lead, *remarks)]
    links = [f'<a href="#{group.lower()}">{group}</a>' for group in sheet.groups]
    if pictures:
        links.append('<a href="#differs">What differs</a>')
    links.append('<a href="#left-out">Not on this sheet</a>')
    out.append(f"<nav>{''.join(links)}</nav>")
    for group, rows in sheet.groups.items():
        out.append(f'<section id="{group.lower()}"><h2>{group}</h2>')
        for row in rows:
            title = f"<code>{escape(row.title)}</code>" if row.code else escape(row.title)
            out.append(f"<h3>{title}</h3>")
            words = [] if pictures else [v for v in row.variants if _is_only_marked(sheet, v)]
            out.append('<div class="cards">')
            out += [_card(sheet, v, row, pictures) for v in row.variants if v not in words]
            out.append("</div>")
            if words:
                out.append(_without_preview(sheet, row, words))
        out.append("</section>")
    if pictures:
        out.append(_differences(sheet))
    out.append('<section id="left-out"><h2>Not on this sheet</h2><dl>')
    for left, reason in left_out(sheet).items():
        out.append(f"<dt><code>{escape(left)}</code></dt><dd>{escape(reason)}</dd>")
    out.append(f"</dl></section><script>{_SCRIPT}</script></html>")
    return "\n".join(out) + "\n"


def _is_only_marked(sheet: Sheet, variant: Variant) -> bool:
    return specimens.not_drawn(first_preview(sheet, variant)[0]) is not None


def _without_preview(sheet: Sheet, row: Row, variants: Iterable[Variant]) -> str:
    """Return a line with the code of *variants*, for which the preview shows only a mark."""
    out = ['<p class="words">The preview does not draw these, and only marks the object:<br>']
    for variant in variants:
        about = [
            f"not on {name}" if text == _LACKS else f"{name}: {text.rstrip('.')}"
            for name, text in notes(sheet, row, variant, None)
        ]
        more = f" ({escape(', '.join(about))})" if about else ""
        out.append(f"<span><code>{escape(variant.caption)}</code>{more}</span>")
    return "\n".join([*out, "</p>"])


def _differences(sheet: Sheet) -> str:
    """Return the list of everything that a simulator shows in another way than the preview."""
    found: dict[tuple[str, str], list[Variant]] = {}
    for variant in sheet.variants():
        for about in _joined(
            (PROGRAMS[program].name, text)
            for program, text in sheet.differs.get(variant.key, {}).items()
        ):
            found.setdefault(about, []).append(variant)
    out = ['<section id="differs"><h2>What differs</h2><dl>']
    for (name, text), variants in found.items():
        links = ", ".join(f'<a href="#{v.key}">{escape(v.caption)}</a>' for v in variants)
        out.append(f"<dt>{escape(name)}</dt><dd>{escape(text)} {links}</dd>")
    return "\n".join([*out, "</dl></section>"])


def left_out(sheet: Sheet) -> dict[str, str]:
    """Return the settings and the arguments that are not on *sheet*, each with the reason."""
    function, reasons = sheet.function, {**specimens.LEFT_OUT, **sheet.left_out}
    names = [*specimens.arguments(function), *specimens.gen_reference.accepted(function)]
    found = {name: reasons[name] for name in names if name in reasons}
    for name, setting in specimens.gen_reference.accepted(function).items():
        enum = getattr(setting.rule, "enum", None)
        if enum is not None and enum in sheet.some:
            calls = (variant.options.get("settings", {}) for variant in sheet.variants())
            shown = {settings[name] for settings in calls if name in settings}
            count = f"{len(shown)} of its {len(offered(enum))} words"
            found[name] = f"The sheet has only {count}. The sheet of button has all of them."
    return found


def _list_unlike(sheet: Sheet, pictures: Pictures) -> None:
    """Print the variants that look different in two programs.

    Say of each one if `Sheet.differs` has no note about it and its previews for the two programs are the same too.
    """
    import specimen_pictures

    for one, two in combinations(PROGRAMS, 2):
        found = list(specimen_pictures.unlike(sheet, one, two, pictures.of))
        if not found:
            continue
        print(f"{PROGRAMS[one].name} and {PROGRAMS[two].name} show these in another way:")
        for variant, count in found:
            noted = {one, two} & sheet.differs.get(variant.key, {}).keys()
            previews = {
                specimens.drawn(specimens.preview(sheet.function, variant, program))
                for program in (one, two)
            }
            why = "a note" if noted else "two previews" if len(previews) > 1 else "no note"
            print(f"  {variant.key}: {count} pixels, and it has {why}")


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the specimen sheet of an object.")
    parser.add_argument("function", choices=specimens.SHEETS)
    parser.add_argument("--out", type=Path, required=True, metavar="DIR")
    parser.add_argument("--run", nargs="+", choices=PROGRAMS, default=(), metavar="VERSION")
    args = parser.parse_args(arguments)
    # It loads the tools that drive C-more, which `--help` does not need.
    import specimen_pictures

    sheet, folder = specimens.sheet(args.function), args.out / "pictures" / args.function
    args.out.mkdir(parents=True, exist_ok=True)
    wrong = False
    for program in args.run:
        run = Path(tempfile.mkdtemp(prefix="pycmore-specimens-")).resolve()
        print(
            f"Taking the pictures in the simulator of {PROGRAMS[program].long}. "
            f"If the run fails, its files stay in {run}.",
            flush=True,
        )
        taken = specimen_pictures.photograph(sheet, program, run)
        specimen_pictures.save(sheet, program, taken, folder / program)
        # Windows can still hold a file there. The pictures are safe already, so that is no error.
        shutil.rmtree(run, ignore_errors=True)
        print(f"{PROGRAMS[program].long}: {len(taken)} variants")
        for problem in specimens.problems(sheet, program, taken):
            wrong = True
            print(f"  {problem}")
    saved = Pictures(sheet, folder)
    for program in specimens.programs(sheet):
        for problem in specimen_pictures.moved_numbers(sheet, program, saved.of):
            wrong = True
            print(f"{PROGRAMS[program].long}: {problem}")
    if args.run:
        _list_unlike(sheet, saved)
    for name, pictures in (
        (sheet.function, saved),
        (f"{sheet.function}-docs", None),
    ):
        path = args.out / f"{name}.html"
        path.write_text(page(sheet, pictures), encoding="utf-8", newline="\n")
        print(path)
    return int(wrong)


if __name__ == "__main__":
    sys.exit(main())
