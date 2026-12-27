import json
from pathlib import Path

import pytest

from scripts import sync_docs


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture
def publication_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, dict]:
    docs = tmp_path / "docs"
    site = tmp_path / "site"
    _write(docs, "README.md", "# Documentation overview\n")
    _write(docs, "getting-started.md", "# Getting started\n")
    _write(docs, "goal.md", "# Internal project goal\n")
    _write(docs, "hardening-notes.md", "# Internal hardening notes\n")
    _write(docs, "security/csrf.md", "# CSRF protection\n")
    _write(docs, "audits/private-audit.md", "# Internal audit\n")
    _write(docs, "lessons/README.md", "# Learning path\n")
    _write(docs, "lessons/02-second.md", "# Lesson two\n")
    _write(docs, "lessons/01-first.md", "# Lesson one\n")
    _write(tmp_path, "src/teloce/version.py", '__version__ = "0.4.0"\n')
    _write(tmp_path, "CHANGELOG.md", "## Unreleased\n\n- A new feature\n\n## 0.3.0\n")

    manifest = {
        "topLinks": [{"title": "Docs", "href": "#/docs/getting-started"}],
        "groups": [
            {
                "title": "Start",
                "routePrefix": "docs",
                "sources": ["README.md", "getting-started.md"],
            },
            {
                "title": "Security",
                "routePrefix": "docs",
                "sourceGlob": "security/*.md",
            },
            {
                "title": "Learn",
                "routePrefix": "learn",
                "sourceGlob": "lessons/*.md",
                "order": "lesson-number",
            },
        ],
    }
    manifest_path = site / "content" / "nav.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    monkeypatch.setattr(sync_docs, "DOCS", docs)
    monkeypatch.setattr(sync_docs, "ROOT", tmp_path)
    monkeypatch.setattr(sync_docs, "SITE", site)
    monkeypatch.setattr(sync_docs, "MANIFEST", manifest_path)
    monkeypatch.setattr(sync_docs, "NAVIGATION", site / "content" / "navigation.json")
    monkeypatch.setattr(
        sync_docs, "SEARCH_INDEX", site / "content" / "search-index.json"
    )
    monkeypatch.setattr(sync_docs, "DESTINATION", site / "content" / "docs")
    return site, manifest


def test_sync_copies_public_docs_and_generates_routes(publication_files) -> None:
    site, _ = publication_files

    sync_docs.main()

    navigation = json.loads(
        (site / "content" / "navigation.json").read_text(encoding="utf-8")
    )
    groups = navigation["groups"]
    assert [page["source"] for page in groups[0]["pages"]] == [
        "README.md",
        "getting-started.md",
    ]
    assert groups[0]["pages"][1]["title"] == "Getting started"
    assert groups[0]["pages"][1]["path"] == "/docs/getting-started"
    assert groups[0]["pages"][1]["rawUrl"] == "content/docs/getting-started.md"
    assert groups[1]["pages"][0]["path"] == "/docs/security-csrf"
    assert [page["source"] for page in groups[2]["pages"]] == [
        "lessons/README.md",
        "lessons/01-first.md",
        "lessons/02-second.md",
    ]
    assert groups[2]["pages"][1]["path"] == "/learn/01-first"
    assert groups[2]["pages"][1]["editUrl"].endswith(
        "/edit/main/docs/lessons/01-first.md"
    )
    assert navigation["version"] == "0.4.0"
    assert navigation["hasUnreleasedChanges"] is True
    search_records = json.loads(
        (site / "content" / "search-index.json").read_text(encoding="utf-8")
    )
    assert len(search_records) == 6
    assert search_records[1]["content"] == "# Getting started\n"
    assert (site / "content" / "docs" / "lessons" / "01-first.md").is_file()
    assert not (site / "content" / "docs" / "goal.md").exists()
    assert not (site / "content" / "docs" / "audits" / "private-audit.md").exists()


def test_sync_rejects_public_markdown_missing_from_navigation(
    publication_files, tmp_path: Path
) -> None:
    _, manifest = publication_files
    _write(sync_docs.DOCS, "new-guide.md", "# New guide\n")

    with pytest.raises(ValueError, match="public docs inventory"):
        sync_docs.build_navigation(manifest)


def test_sync_rejects_parent_traversal_sources(publication_files) -> None:
    _, manifest = publication_files
    manifest["groups"][0]["sources"].append("../outside.md")

    with pytest.raises(ValueError, match="Unsafe documentation source path"):
        sync_docs.build_navigation(manifest)
