import json
from pathlib import Path

from scripts import sync_site_content


def test_blog_pages_publish_versioned_changelog_without_unreleased_section(
    tmp_path: Path, monkeypatch
) -> None:
    content = tmp_path / "site" / "content"
    content.mkdir(parents=True)
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        "## Unreleased\n\n- Not released yet\n\n"
        "## 1.2.3\n\n### Added\n\n- Shipped feature\n\n"
        "## 1.2.2\n\n- Previous feature\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(sync_site_content, "CONTENT", content)
    monkeypatch.setattr(sync_site_content, "CHANGELOG", changelog)

    pages = sync_site_content.build_blog_pages()

    assert [page["path"] for page in pages] == [
        "/blog",
        "/blog/1-2-3",
        "/blog/1-2-2",
    ]
    release = (content / "blog" / "release-1-2-3.md").read_text(encoding="utf-8")
    assert "Shipped feature" in release
    assert "Not released yet" not in release


def test_example_pages_copy_only_real_readmes(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "repo"
    examples = root / "examples"
    content = tmp_path / "site" / "content"
    readme = examples / "small-app" / "README.md"
    readme.parent.mkdir(parents=True)
    readme.write_text("# Small app\n\nA runnable example.\n", encoding="utf-8")
    (examples / "without-readme").mkdir()
    monkeypatch.setattr(sync_site_content, "ROOT", root)
    monkeypatch.setattr(sync_site_content, "EXAMPLES", examples)
    monkeypatch.setattr(sync_site_content, "CONTENT", content)

    pages = sync_site_content.build_example_pages()

    assert [page["path"] for page in pages] == ["/examples", "/examples/small-app"]
    assert (content / "examples" / "small-app.md").read_text(
        encoding="utf-8"
    ) == readme.read_text(encoding="utf-8")
    assert "[Small app](#/examples/small-app)" in (
        content / "examples" / "index.md"
    ).read_text(encoding="utf-8")


def test_search_index_replaces_generated_page_records(
    tmp_path: Path, monkeypatch
) -> None:
    site = tmp_path / "site"
    content = site / "content"
    raw = content / "pages" / "community.md"
    raw.parent.mkdir(parents=True)
    raw.write_text("# Community\n", encoding="utf-8")
    (content / "home.md").write_text("# Home\n", encoding="utf-8")
    index = content / "search-index.json"
    index.write_text(
        json.dumps(
            [
                {"id": "/docs/start", "collection": "docs"},
                {"id": "/community", "collection": "community"},
                {"id": "/ui/button", "collection": "ui"},
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(sync_site_content, "SITE", site)
    monkeypatch.setattr(sync_site_content, "CONTENT", content)
    page = {
        "path": "/community",
        "title": "Community",
        "collection": "community",
        "rawUrl": "content/pages/community.md",
    }

    sync_site_content.write_search_index({}, [{"pages": [page]}])
    sync_site_content.write_search_index({}, [{"pages": [page]}])

    records = json.loads(index.read_text(encoding="utf-8"))
    assert [record["id"] for record in records] == [
        "/docs/start",
        "/",
        "/community",
    ]
    assert records[-1]["content"] == "# Community\n"
