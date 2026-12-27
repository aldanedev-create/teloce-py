#!/usr/bin/env python3
"""Check generated site assets, published routes and local Markdown links."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
CONTENT = SITE / "content"
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\((?:<([^>]+)>|([^)]+))\)")


class AssetParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.paths: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        for name in ("href", "src"):
            value = attributes.get(name)
            if value:
                self.paths.append(value)


def _local_url(value: str) -> str | None:
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc or value.startswith(("#", "data:")):
        return None
    return unquote(parsed.path)


def _content_pages(navigation: dict) -> list[dict]:
    groups = [*navigation.get("groups", []), *navigation.get("specialGroups", [])]
    return [page for group in groups for page in group["pages"]]


def _markdown_source(page: dict) -> Path:
    source = page.get("markdownSource") or f"docs/{page['source']}"
    return (ROOT / source).resolve()


def _check_markdown_links(
    path: Path, source_path: Path, routes: set[str], errors: list[str]
) -> None:
    text = path.read_text(encoding="utf-8")
    for match in MARKDOWN_LINK.finditer(text):
        destination = (match.group(1) or match.group(2) or "").strip()
        if not destination or destination.startswith(
            ("http:", "https:", "mailto:", "tel:")
        ):
            continue
        if destination.startswith("#/"):
            route = urlsplit(destination[1:]).path.rstrip("/") or "/"
            if route not in routes:
                errors.append(
                    f"{path.relative_to(ROOT)} links to unknown route {route}"
                )
            continue
        if destination.startswith("#"):
            continue
        parsed = urlsplit(destination)
        if parsed.scheme or parsed.netloc:
            continue
        target_text = unquote(parsed.path)
        if not target_text:
            continue
        target = (source_path.parent / target_text).resolve()
        if target_text.startswith("/"):
            target = (ROOT / target_text.lstrip("/")).resolve()
        if not target.is_relative_to(ROOT) or not target.exists():
            errors.append(
                f"{path.relative_to(ROOT)} links to missing source {destination}"
            )


def check_site() -> list[str]:
    errors: list[str] = []
    required = [
        SITE / "index.html",
        SITE / "llms.txt",
        SITE / "llms-full.txt",
        CONTENT / "navigation.json",
        CONTENT / "search-index.json",
        CONTENT / "ui-components.json",
        CONTENT / "home.md",
    ]
    for path in required:
        if not path.is_file():
            errors.append(f"Missing required site file: {path.relative_to(ROOT)}")
    if errors:
        return errors

    navigation = json.loads((CONTENT / "navigation.json").read_text(encoding="utf-8"))
    pages = _content_pages(navigation)
    ui_components = json.loads(
        (CONTENT / "ui-components.json").read_text(encoding="utf-8")
    )
    routes = {"/", *(page["path"] for page in pages)}
    routes.update(component["path"] for component in ui_components)
    seen_routes: set[str] = set()
    seen_raw: set[str] = set()

    for page in pages:
        route = page["path"]
        if route in seen_routes:
            errors.append(f"Duplicate route: {route}")
        seen_routes.add(route)
        raw_url = page.get("rawUrl")
        if not raw_url:
            errors.append(f"Page has no raw Markdown URL: {route}")
            continue
        raw_path = SITE / raw_url
        if not raw_path.is_file():
            errors.append(f"{route} points to missing Markdown {raw_url}")
            continue
        if raw_url in seen_raw:
            errors.append(f"Duplicate raw Markdown URL: {raw_url}")
        seen_raw.add(raw_url)
        source_path = _markdown_source(page)
        if not source_path.is_relative_to(ROOT) or not source_path.exists():
            errors.append(f"{route} has missing Markdown source {source_path}")
        else:
            _check_markdown_links(raw_path, source_path, routes, errors)
    _check_markdown_links(
        CONTENT / "home.md",
        ROOT / "docs" / "README.md",
        routes,
        errors,
    )

    expected_sources = {
        source
        for group in navigation.get("groups", [])
        for source in (page["source"] for page in group["pages"])
    }
    copied_sources = {
        path.relative_to(CONTENT / "docs").as_posix()
        for path in (CONTENT / "docs").rglob("*.md")
    }
    if expected_sources != copied_sources:
        errors.append(
            "Published Markdown inventory differs from navigation: "
            f"missing={sorted(expected_sources - copied_sources)}, "
            f"unexpected={sorted(copied_sources - expected_sources)}"
        )
    if any(
        part in {"audits", "goal.md", "hardening-notes.md"}
        for path in (CONTENT / "docs").rglob("*")
        for part in (path.name, *path.parts)
    ):
        errors.append(
            "Internal audit or planning material is present in published docs"
        )

    for html_path in [SITE / "index.html", *SITE.glob("demos/ui/*/index.html")]:
        parser = AssetParser()
        parser.feed(html_path.read_text(encoding="utf-8"))
        for value in parser.paths:
            local = _local_url(value)
            if local is None:
                continue
            target = (html_path.parent / local).resolve()
            if not target.is_relative_to(SITE.resolve()) or not target.is_file():
                errors.append(
                    f"{html_path.relative_to(ROOT)} references missing asset {value}"
                )

    for component in ui_components:
        demo = SITE / component["demoUrl"]
        if not demo.is_file():
            errors.append(
                f"{component['path']} has no compiled demo: {component['demoUrl']}"
            )
        elif not (demo.parent / "static" / "js" / "App.js").is_file():
            errors.append(f"{component['path']} has no compiled JavaScript entry")
        source = ROOT / component["sourcePath"]
        if not source.is_file():
            errors.append(
                f"{component['path']} has missing source: {component['sourcePath']}"
            )

    search_records = json.loads(
        (CONTENT / "search-index.json").read_text(encoding="utf-8")
    )
    search_routes = [record["path"] for record in search_records]
    if set(search_routes) != routes:
        errors.append(
            "Search index does not cover every published route: "
            f"missing={sorted(routes - set(search_routes))}, "
            f"unexpected={sorted(set(search_routes) - routes)}"
        )

    for index_file in (SITE / "llms.txt",):
        for match in MARKDOWN_LINK.finditer(index_file.read_text(encoding="utf-8")):
            target_text = match.group(1) or match.group(2) or ""
            target = (SITE / unquote(urlsplit(target_text).path)).resolve()
            if not target.is_relative_to(SITE.resolve()) or not target.is_file():
                errors.append(
                    f"{index_file.relative_to(ROOT)} links to missing file {target_text}"
                )

    if errors:
        return errors
    print(
        f"Site check passed: {len(pages)} Markdown pages, "
        f"{len(ui_components)} UI demos, {len(routes)} routes."
    )
    return []


def main() -> int:
    errors = check_site()
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
