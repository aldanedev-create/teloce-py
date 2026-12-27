#!/usr/bin/env python3
"""Copy published Markdown and generate the site's navigation manifest."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SITE = ROOT / "site"
MANIFEST = SITE / "content" / "nav.json"
NAVIGATION = SITE / "content" / "navigation.json"
SEARCH_INDEX = SITE / "content" / "search-index.json"
DESTINATION = SITE / "content" / "docs"
REPO_URL = "https://github.com/aldanedev-create/teloce-py/"
INTERNAL_DOCS = {"goal.md", "hardening-notes.md"}


def _safe_markdown_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or path.suffix != ".md":
        raise ValueError(f"Unsafe documentation source path: {value}")
    return path


def _expected_sources() -> set[str]:
    root_pages = {
        page.name for page in DOCS.glob("*.md") if page.name not in INTERNAL_DOCS
    }
    security_pages = {
        page.relative_to(DOCS).as_posix() for page in (DOCS / "security").glob("*.md")
    }
    lessons = {
        page.relative_to(DOCS).as_posix() for page in (DOCS / "lessons").glob("*.md")
    }
    return root_pages | security_pages | lessons


def _lesson_order(source: str) -> tuple[int, int, str]:
    name = Path(source).stem
    if name.casefold() == "readme":
        return (0, 0, name.casefold())
    match = re.match(r"(\d+)-", name)
    if match:
        return (1, int(match.group(1)), name.casefold())
    return (2, 0, name.casefold())


def _page_title(source: Path) -> str:
    text = (DOCS / source).read_text(encoding="utf-8")
    for line in text.splitlines():
        heading = re.match(r"^\s*#\s+(.+?)\s*#*\s*$", line)
        if heading:
            title = re.sub(r"`([^`]+)`", r"\1", heading.group(1))
            return re.sub(r"\s+", " ", title).strip()
    return source.stem.replace("-", " ").replace("_", " ").title()


def _project_metadata() -> tuple[str, bool]:
    version_text = (ROOT / "src" / "teloce" / "version.py").read_text(encoding="utf-8")
    version_match = re.search(r'(?m)^__version__\s*=\s*"([^"]+)"', version_text)
    if not version_match:
        raise ValueError("Could not read Teloce-Py version from src/teloce/version.py")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased_match = re.search(r"(?ms)^## Unreleased\s*(.*?)(?=^## |\Z)", changelog)
    has_unreleased_changes = bool(
        unreleased_match and re.search(r"(?m)^-\s+", unreleased_match.group(1))
    )
    return version_match.group(1), has_unreleased_changes


def _page_slug(source: Path, route_prefix: str) -> str:
    parts = source.with_suffix("").parts
    if route_prefix == "learn" and parts[0] == "lessons":
        parts = parts[1:]
    slug = "-".join(parts).casefold()
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")
    if not slug:
        raise ValueError(f"Could not make a route slug from {source.as_posix()}")
    return slug


def _edit_url(source: Path) -> str:
    encoded_path = "/".join(quote(part) for part in source.parts)
    return f"{REPO_URL}edit/main/docs/{encoded_path}"


def _group_sources(group: dict) -> list[str]:
    sources = list(group.get("sources", []))
    source_glob = group.get("sourceGlob")
    if source_glob is not None:
        pattern = _safe_markdown_path(source_glob)
        sources.extend(
            path.relative_to(DOCS).as_posix()
            for path in (DOCS / pattern.parent).glob(pattern.name)
        )
    if group.get("order") == "lesson-number":
        sources.sort(key=_lesson_order)
    return sources


def build_navigation(manifest: dict) -> tuple[dict, list[Path]]:
    groups = []
    sources_seen: set[str] = set()
    paths_seen: set[str] = set()
    copied_sources = []

    for group in manifest["groups"]:
        route_prefix = group.get("routePrefix", "docs")
        pages = []
        for name in _group_sources(group):
            source = _safe_markdown_path(name)
            source_name = source.as_posix()
            source_file = (DOCS / source).resolve()
            if not source_file.is_relative_to(DOCS.resolve()):
                raise ValueError(f"Documentation source leaves docs/: {name}")
            if not source_file.is_file():
                raise FileNotFoundError(
                    f"Documentation source does not exist: {DOCS / source}"
                )
            if source_name in sources_seen:
                raise ValueError(
                    f"Documentation source is listed more than once: {name}"
                )
            sources_seen.add(source_name)
            copied_sources.append(source)

            slug = _page_slug(source, route_prefix)
            path = f"/{route_prefix}/{slug}"
            if path in paths_seen:
                raise ValueError(f"Duplicate documentation route: {path}")
            paths_seen.add(path)
            pages.append(
                {
                    "title": _page_title(source),
                    "slug": slug,
                    "source": source_name,
                    "markdownSource": f"docs/{source_name}",
                    "markdownUrl": f"content/docs/{source_name}",
                    "rawUrl": f"content/docs/{source_name}",
                    "path": path,
                    "collection": route_prefix,
                    "editUrl": _edit_url(source),
                }
            )
        groups.append({"title": group["title"], "pages": pages})

    expected = _expected_sources()
    if sources_seen != expected:
        missing = sorted(expected - sources_seen)
        unexpected = sorted(sources_seen - expected)
        raise ValueError(
            f"Published documentation sources do not match the public docs inventory; "
            f"missing={missing}, unexpected={unexpected}"
        )

    version, has_unreleased_changes = _project_metadata()
    return {
        "topLinks": manifest.get("topLinks", []),
        "groups": groups,
        "version": version,
        "hasUnreleasedChanges": has_unreleased_changes,
    }, copied_sources


def build_search_records(navigation: dict) -> list[dict]:
    return [
        {
            "id": page["path"],
            "path": page["path"],
            "title": page["title"],
            "collection": page["collection"],
            "content": (DOCS / page["source"]).read_text(encoding="utf-8"),
        }
        for group in navigation["groups"]
        for page in group["pages"]
    ]


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    navigation, sources = build_navigation(manifest)
    for source in sources:
        destination = DESTINATION / source
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DOCS / source, destination)
    NAVIGATION.write_text(
        json.dumps(navigation, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    SEARCH_INDEX.write_text(
        json.dumps(build_search_records(navigation), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    learn_count = sum(
        len(group["pages"])
        for group in navigation["groups"]
        if group["pages"] and group["pages"][0]["collection"] == "learn"
    )
    print(
        f"Synced {len(sources) - learn_count} documentation page(s) and "
        f"{learn_count} lesson page(s) into {DESTINATION.relative_to(SITE.parent)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
