#!/usr/bin/env python3
"""Generate the site's blog, example pages and AI-readable Markdown indexes."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
CONTENT = SITE / "content"
NAVIGATION = CONTENT / "navigation.json"
CHANGELOG = ROOT / "CHANGELOG.md"
EXAMPLES = ROOT / "examples"
REPO_URL = "https://github.com/aldanedev-create/teloce-py/"


def _source_url(path: str, kind: str = "blob") -> str:
    encoded = "/".join(quote(part) for part in Path(path).parts)
    return f"{REPO_URL}{kind}/main/{encoded}"


def _markdown_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        match = re.match(r"^\s*#\s+(.+?)\s*#*\s*$", line)
        if match:
            return re.sub(r"`([^`]+)`", r"\1", match.group(1)).strip()
    return fallback


def _release_sections(changelog: str) -> list[tuple[str, str]]:
    headings = list(re.finditer(r"(?m)^##\s+(.+?)\s*$", changelog))
    releases = []
    for index, heading in enumerate(headings):
        version = heading.group(1).strip()
        if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.-]+)?", version):
            continue
        end = (
            headings[index + 1].start() if index + 1 < len(headings) else len(changelog)
        )
        body = changelog[heading.end() : end].strip()
        releases.append((version, body))
    return releases


def _write_markdown(relative: str, text: str) -> None:
    destination = CONTENT / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text.rstrip() + "\n", encoding="utf-8")


def _page(
    *,
    title: str,
    slug: str,
    path: str,
    markdown_path: str,
    markdown_source: str,
    source_url: str,
    collection: str,
) -> dict:
    return {
        "title": title,
        "slug": slug,
        "source": markdown_source,
        "markdownSource": markdown_source,
        "markdownUrl": f"content/{markdown_path}",
        "rawUrl": f"content/{markdown_path}",
        "path": path,
        "collection": collection,
        "editUrl": source_url,
    }


def build_blog_pages() -> list[dict]:
    changelog = CHANGELOG.read_text(encoding="utf-8")
    releases = _release_sections(changelog)
    pages = []
    index_lines = [
        "# Teloce-Py release notes",
        "",
        "Versioned release notes are generated from the repository changelog.",
        "",
    ]
    for version, body in releases:
        slug = version.replace(".", "-").casefold()
        filename = f"blog/release-{slug}.md"
        _write_markdown(filename, f"# Teloce-Py {version}\n\n{body}")
        page = _page(
            title=f"Teloce-Py {version}",
            slug=slug,
            path=f"/blog/{slug}",
            markdown_path=filename,
            markdown_source="CHANGELOG.md",
            source_url=_source_url("CHANGELOG.md"),
            collection="blog",
        )
        pages.append(page)
        index_lines.append(f"- [{page['title']}](#/blog/{slug})")
    if not pages:
        raise ValueError("CHANGELOG.md contains no versioned release sections")
    _write_markdown("blog/index.md", "\n".join(index_lines))
    return [
        _page(
            title="Blog",
            slug="blog",
            path="/blog",
            markdown_path="blog/index.md",
            markdown_source="CHANGELOG.md",
            source_url=_source_url("CHANGELOG.md"),
            collection="blog",
        ),
        *pages,
    ]


def build_example_pages() -> list[dict]:
    pages = []
    index_lines = [
        "# Examples",
        "",
        "Runnable example projects maintained in this repository. These are learning",
        "and integration examples, not customer endorsements.",
        "",
    ]
    for readme in sorted(EXAMPLES.glob("*/README.md")):
        directory = readme.parent.name
        slug = re.sub(r"[^a-z0-9]+", "-", directory.casefold()).strip("-")
        source_path = readme.relative_to(ROOT).as_posix()
        content = readme.read_text(encoding="utf-8")
        title = _markdown_title(content, directory.replace("-", " ").title())
        filename = f"examples/{slug}.md"
        destination = CONTENT / filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(readme, destination)
        page = _page(
            title=title,
            slug=slug,
            path=f"/examples/{slug}",
            markdown_path=filename,
            markdown_source=source_path,
            source_url=_source_url(source_path),
            collection="examples",
        )
        pages.append(page)
        index_lines.append(f"- [{title}](#/examples/{slug})")
    _write_markdown("examples/index.md", "\n".join(index_lines))
    return [
        _page(
            title="Examples",
            slug="examples",
            path="/examples",
            markdown_path="examples/index.md",
            markdown_source="examples",
            source_url=_source_url("examples"),
            collection="examples",
        ),
        *pages,
    ]


def _static_page(
    title: str, slug: str, path: str, filename: str, source_path: str
) -> dict:
    if not (CONTENT / filename).is_file():
        raise FileNotFoundError(f"Missing static Markdown page: {filename}")
    return _page(
        title=title,
        slug=slug,
        path=path,
        markdown_path=filename,
        markdown_source=source_path,
        source_url=_source_url(source_path),
        collection="community",
    )


def _all_pages(navigation: dict, special_groups: list[dict]) -> list[dict]:
    docs = [page for group in navigation["groups"] for page in group["pages"]]
    special = [page for group in special_groups for page in group["pages"]]
    return [*docs, *special]


def write_llms_files(navigation: dict, special_groups: list[dict]) -> None:
    pages = _all_pages(navigation, special_groups)
    preamble = [
        "# Teloce-Py",
        "",
        f"> Version {navigation['version']} documentation. "
        + (
            "The Unreleased changelog may describe changes not yet shipped."
            if navigation.get("hasUnreleasedChanges")
            else "Published release documentation."
        ),
        "",
        "Each link points to the raw published Markdown file.",
        "",
    ]
    for collection, heading in (
        ("docs", "Documentation and lessons"),
        ("blog", "Release notes"),
        ("examples", "Examples"),
        ("community", "Community and AI support"),
    ):
        matches = [page for page in pages if page["collection"] == collection]
        if not matches:
            continue
        preamble.extend([f"## {heading}", ""])
        for page in matches:
            preamble.append(f"- [{page['title']}]({page['rawUrl']})")
        preamble.append("")
    (SITE / "llms.txt").write_text(
        "\n".join(preamble).rstrip() + "\n", encoding="utf-8"
    )

    full = [
        "# Teloce-Py published documentation",
        "",
        f"Version {navigation['version']}.",
        "",
    ]
    for page in pages:
        raw_path = SITE / page["rawUrl"]
        full.extend(
            [
                f"\n\n---\n\n# {page['title']}\n",
                raw_path.read_text(encoding="utf-8").strip(),
            ]
        )
    (SITE / "llms-full.txt").write_text(
        "\n".join(full).rstrip() + "\n", encoding="utf-8"
    )


def write_search_index(navigation: dict, special_groups: list[dict]) -> None:
    path = CONTENT / "search-index.json"
    records = [
        record
        for record in json.loads(path.read_text(encoding="utf-8"))
        if record["collection"] not in {"home", "blog", "examples", "community", "ui"}
    ]
    home_markdown = (CONTENT / "home.md").read_text(encoding="utf-8")
    records.append(
        {
            "id": "/",
            "path": "/",
            "title": "Teloce-Py",
            "collection": "home",
            "content": home_markdown,
        }
    )
    for page in (page for group in special_groups for page in group["pages"]):
        records.append(
            {
                "id": page["path"],
                "path": page["path"],
                "title": page["title"],
                "collection": page["collection"],
                "content": (SITE / page["rawUrl"]).read_text(encoding="utf-8"),
            }
        )
    path.write_text(json.dumps(records, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    navigation = json.loads(NAVIGATION.read_text(encoding="utf-8"))
    blog_pages = build_blog_pages()
    example_pages = build_example_pages()
    static_pages = [
        _static_page(
            "Community",
            "community",
            "/community",
            "pages/community.md",
            "site/content/pages/community.md",
        ),
        _static_page(
            "Build with AI",
            "build-with-ai",
            "/build-with-ai",
            "pages/build-with-ai.md",
            "site/content/pages/build-with-ai.md",
        ),
    ]
    special_groups = [
        {"title": "Blog", "pages": blog_pages},
        {"title": "Examples", "pages": example_pages},
        {"title": "Community", "pages": static_pages},
    ]
    navigation["specialGroups"] = special_groups
    NAVIGATION.write_text(
        json.dumps(navigation, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    write_search_index(navigation, special_groups)
    write_llms_files(navigation, special_groups)
    print(
        f"Synced {len(blog_pages) + len(example_pages) + len(static_pages)} "
        "blog, example, community and AI-support pages"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
