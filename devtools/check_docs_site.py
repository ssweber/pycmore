"""Validate generated documentation inputs, their published routes and the links to them.

`zensical build --strict` checks the links from one page of the site to another. `broken_links` checks those that
it does not see: a full URL in any file of `linking_files`, and a relative link in a Markdown file that is not on
the site.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse

EXPECTED_REFERENCE_SOURCES = {
    PurePosixPath("reference/index.md"),
    PurePosixPath("reference/api/tags.md"),
    PurePosixPath("reference/api/events.md"),
    PurePosixPath("reference/api/messages.md"),
    PurePosixPath("reference/api/language.md"),
    PurePosixPath("reference/api/click.md"),
    PurePosixPath("reference/api/colors.md"),
    PurePosixPath("reference/api/screens.md"),
    PurePosixPath("reference/api/screen-settings.md"),
}
EXPECTED_AUTHORED_SOURCES = {
    PurePosixPath("index.md"),
    PurePosixPath("getting-started/first-screen.md"),
    PurePosixPath("getting-started/quickstart.md"),
    PurePosixPath("guides/command.md"),
    PurePosixPath("guides/command-details.md"),
    PurePosixPath("guides/nicknames.md"),
    PurePosixPath("guides/screenshots.md"),
    PurePosixPath("guides/files.md"),
    PurePosixPath("guides/screens.md"),
    PurePosixPath("guides/screens-objects.md"),
    PurePosixPath("guides/screens-tags.md"),
    PurePosixPath("guides/screens-look.md"),
    PurePosixPath("guides/screens-import.md"),
    PurePosixPath("guides/screens-micro.md"),
    PurePosixPath("guides/screens-old-project.md"),
    PurePosixPath("guides/translations.md"),
    PurePosixPath("guides/recovery.md"),
    PurePosixPath("guides/cheatsheet.md"),
    PurePosixPath("guides/examples.md"),
    PurePosixPath("limits.md"),
    PurePosixPath("formats/index.md"),
    PurePosixPath("formats/tags.md"),
    PurePosixPath("formats/messages.md"),
    PurePosixPath("formats/events.md"),
    PurePosixPath("formats/language.md"),
    PurePosixPath("formats/click.md"),
}
EXPECTED_SITEMAP_SOURCES = EXPECTED_AUTHORED_SOURCES | EXPECTED_REFERENCE_SOURCES
MARKDOWN_LINK = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://pyrung.com/pycmore"
SITE_LINK = re.compile(re.escape(SITE_URL) + r"/[^\s()<>\[\]\"'`\\]*")
# `src/pycmore/_agents.py` writes the address of the site as one of these.
SITE_NAMES = re.compile(r"\{(?:DOCS|docs)\}")


def ascii_text(value: object) -> str:
    return str(value).encode("ascii", errors="backslashreplace").decode("ascii")


def _route_for_source(source: PurePosixPath) -> PurePosixPath:
    if source.name == "index.md":
        return source.with_name("index.html")
    return source.with_suffix("") / "index.html"


def _route_for_url(url: str, site_prefix: str) -> PurePosixPath | None:
    parsed = urlparse(url)
    path = unquote(parsed.path)
    if not path.startswith(site_prefix):
        return None
    relative = path[len(site_prefix) :].lstrip("/")
    if not relative or path.endswith("/"):
        return PurePosixPath(relative) / "index.html"
    candidate = PurePosixPath(relative)
    return candidate if candidate.suffix else candidate / "index.html"


class _Anchors(HTMLParser):
    """Collect the `id` of each element of a page."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.found: set[str] = set()
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.found |= {value for name, value in attrs if name == "id" and value}


def linking_files(root: Path) -> Iterator[Path]:
    """Yield the files of the repository that can link to the site."""
    yield from (root / name for name in ("README.md", "CHANGELOG.md", "AGENTS.md"))
    for folder, pattern in (("docs", "*.md"), ("src", "*.md"), ("src", "*.py")):
        yield from sorted((root / folder).rglob(pattern))


def broken_links(root: Path, site: Path) -> list[str]:
    """Return a line for each link in *root* to a page or an anchor that *site* does not have."""
    anchors: dict[PurePosixPath, set[str]] = {}
    errors = []

    def check(file: Path, link: str, route: PurePosixPath, anchor: str) -> None:
        page = site / route
        name = file.relative_to(root).as_posix()
        if not page.is_file():
            errors.append(f"{name} links to a page that the site does not have: {link}")
        elif anchor:
            if route not in anchors:
                anchors[route] = _Anchors(page.read_text(encoding="utf-8")).found
            if unquote(anchor) not in anchors[route]:
                errors.append(f"{name} links to an anchor that the page does not have: {link}")

    for file in linking_files(root):
        text = SITE_NAMES.sub(SITE_URL, file.read_text(encoding="utf-8"))
        for link in SITE_LINK.findall(text):
            link = link.rstrip(".,:;")
            route = _route_for_url(link, "/pycmore/")
            assert route is not None
            check(file, link, route, urlparse(link).fragment)
        in_docs = file.is_relative_to(root / "docs")
        if file.suffix != ".md" or (in_docs and "research" not in file.parts):
            continue
        for link in MARKDOWN_LINK.findall(text):
            path, _, anchor = link.partition("#")
            target = (file.parent / path).resolve()
            if "://" in link or not path or not target.is_relative_to(root / "docs"):
                continue
            source = PurePosixPath(target.relative_to(root / "docs").as_posix())
            if source in EXPECTED_AUTHORED_SOURCES:
                check(file, link, _route_for_source(source), anchor)
            elif not target.exists():
                errors.append(f"{file.relative_to(root).as_posix()} links to no file: {link}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docs", type=Path, help="Documentation source directory")
    parser.add_argument("site", type=Path, help="Generated site directory")
    args = parser.parse_args()

    docs = args.docs.resolve()
    site = args.site.resolve()
    errors: list[str] = []

    actual_authored = {
        PurePosixPath(path.relative_to(docs).as_posix())
        for path in docs.rglob("*.md")
        if "reference" not in path.relative_to(docs).parts
        and path.name.lower() not in {"agents.md", "claude.md"}
    }
    if actual_authored != EXPECTED_AUTHORED_SOURCES:
        missing = sorted(EXPECTED_AUTHORED_SOURCES - actual_authored)
        extra = sorted(actual_authored - EXPECTED_AUTHORED_SOURCES)
        if missing:
            errors.append("missing authored sources: " + ", ".join(map(str, missing)))
        if extra:
            errors.append("unexpected authored sources: " + ", ".join(map(str, extra)))

    actual_references = {
        PurePosixPath(path.relative_to(docs).as_posix())
        for path in (docs / "reference").rglob("*.md")
    }
    if actual_references != EXPECTED_REFERENCE_SOURCES:
        missing = sorted(EXPECTED_REFERENCE_SOURCES - actual_references)
        extra = sorted(actual_references - EXPECTED_REFERENCE_SOURCES)
        if missing:
            errors.append("missing generated reference sources: " + ", ".join(map(str, missing)))
        if extra:
            errors.append("unexpected generated reference sources: " + ", ".join(map(str, extra)))

    sitemap_file = site / "sitemap.xml"
    sitemap = sitemap_file.read_text(encoding="utf-8") if sitemap_file.is_file() else ""
    for source in sorted(EXPECTED_AUTHORED_SOURCES | EXPECTED_REFERENCE_SOURCES):
        route = _route_for_source(source)
        if not (site / Path(route.as_posix())).is_file():
            errors.append(f"missing documentation route: {route}")
        if source in EXPECTED_SITEMAP_SOURCES:
            public_route = "/pycmore/" + route.parent.as_posix().strip(".") + "/"
            if public_route.replace("//", "/") not in sitemap:
                errors.append(f"documentation route missing from sitemap: {public_route}")

    source_llms = docs / "llms.txt"
    built_llms = site / "llms.txt"
    if not source_llms.is_file():
        errors.append("missing generated docs/llms.txt")
    elif not built_llms.is_file():
        errors.append("missing published site/llms.txt")
    elif source_llms.read_bytes() != built_llms.read_bytes():
        errors.append("published llms.txt does not match the generated source")
    else:
        llms_text = built_llms.read_text(encoding="utf-8")
        for url in MARKDOWN_LINK.findall(llms_text):
            if urlparse(url).path.endswith(".md"):
                errors.append(f"llms.txt uses a Markdown route: {url}")
            route = _route_for_url(url, "/pycmore/")
            if route is not None and not (site / Path(route.as_posix())).is_file():
                errors.append(f"llms.txt target is not published: {url}")

    errors.extend(broken_links(ROOT, site))

    for llms_full in (docs / "llms-full.txt", site / "llms-full.txt"):
        if llms_full.exists():
            errors.append(f"llms-full.txt must not be generated: {llms_full}")

    if errors:
        for error in errors:
            print(f"ERROR: {ascii_text(error)}")
        print(f"ERROR: docs-site check found {len(errors)} problem(s).")
        return 1

    print("OK: authored/generated docs inputs, routes, llms.txt and the links to the site match.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
