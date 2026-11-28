"""Tests for the shared HTML document builder used by prerender and PPR hosts."""

import json

import pytest

from teloce.build import Builder
from teloce.cli.main import main
from teloce.server.document import (
    build_document,
    csp_attribute,
    css_links,
    hydrate_script,
)


def _build(tmp_path, source="<template><h1>{{ title }}</h1></template>"):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/App.html").write_text(source, encoding="utf-8")
    result = Builder(
        {"ssr": True, "html_mode": True, "source_roots": ["ui"]}
    ).build(tmp_path)
    assert not result["failed"], result["errors"]
    return tmp_path / "dist"


def _render(dist):
    from teloce.server import Renderer

    renderer = Renderer(dist)
    return renderer, renderer.render("ui/App.html", {"title": "Hello"})


def test_prerender_output_matches_the_extracted_document_builder(tmp_path):
    """A commit-to-commit byte-for-byte guard on the CLI output."""
    dist = _build(tmp_path)
    renderer, result = _render(dist)
    client = renderer.entries["ui/App.html"]["client"]
    script_url = json.dumps("/" + client).replace("<", "\\u003c")
    styles = sorted(
        {
            item.get("output", "")
            for item in renderer.manifest.get("files", [])
            if str(item.get("output", "")).endswith(".css")
        }
    )
    css = "".join(
        f'<link rel="stylesheet" href="/{html_escape(path)}">'
        for path in styles
    )
    expected = (
        '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        + css
        + '</head><body><div id="app" data-teloce-ssr="1">'
        + result.html
        + '</div><script type="module">import { hydrate } from '
        + script_url
        + ';hydrate("#app",'
        + result.props_json
        + ");</script></body></html>"
    )
    data = tmp_path / "public.json"
    data.write_text(json.dumps({"title": "Hello"}), encoding="utf-8")
    assert (
        main(["prerender", "ui/App.html", "--build-dir", str(dist), "--data", str(data)])
        == 0
    )
    actual = (dist / "index.html").read_text(encoding="utf-8")
    assert actual == expected
    assert build_document(dist, renderer, result) == expected


def html_escape(value):
    import html

    return html.escape(value, quote=True)


def test_document_builder_accepts_head_and_csp_nonce(tmp_path):
    dist = _build(tmp_path)
    renderer, result = _render(dist)
    document = build_document(
        dist,
        renderer,
        result,
        head=("<title>Hi</title>",),
        csp_nonce="abc123",
    )
    assert '<title>Hi</title>' in document
    assert '<script type="module" nonce="abc123">' in document
    assert "abc123" not in result.props_json


def test_csp_attribute_escapes_the_nonce():
    assert csp_attribute(None) == ""
    assert csp_attribute("a b") == ' nonce="a b"'
    with pytest.raises(ValueError, match="nonce"):
        csp_attribute('"><script>')


def test_css_links_escape_paths():
    assert css_links(["a.css", "b.css"]) == (
        '<link rel="stylesheet" href="/a.css">'
        '<link rel="stylesheet" href="/b.css">'
    )
    assert "quote" not in css_links(["q.css"])
    assert 'href="/../x.css"' in css_links(["../x.css"])


def test_hydrate_script_escapes_data_and_target():
    from teloce.server import props_json

    script = hydrate_script(
        "/ui/App.js", props_json({"x": "</script>"}), "#app", nonce="n1"
    )
    assert 'nonce="n1"' in script
    assert "\\u003c/script" in script
    assert "hydrate(\"#app\"" in script
