"""Build-time static shells: serve from disk/CDN, render only boundaries."""

import json

import pytest

from teloce.build import Builder
from teloce.server import Renderer, SSRRequest
from teloce.server.document import build_stream_document


def build(tmp_path):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/App.html").write_text(
        '<template><main><h1>Projects</h1>'
        '<Defer id="feed"><p>{{ feed }}</p>'
        '<template #fallback><p>Loading</p></template></Defer>'
        "</main></template>",
        encoding="utf-8",
    )
    result = Builder({"ssr": True, "html_mode": True, "source_roots": ["ui"]}).build(
        tmp_path
    )
    assert not result["failed"], result["errors"]
    return tmp_path / "dist"


def test_build_writes_static_shell_and_boundary_list(tmp_path):
    dist = build(tmp_path)
    manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["ssr"]["entries"]["ui/App.html"]
    assert entry["program_version"] == 2
    assert entry["deferred"] == ["feed"]
    shell_path = dist / entry["shell"]
    assert shell_path.is_file()
    shell = shell_path.read_text(encoding="utf-8")
    assert "<!doctype html>" in shell
    assert 'data-teloce-defer="feed"' in shell
    assert 'data-teloce-defer-state="pending"' in shell


def test_static_shell_matches_a_fresh_render(tmp_path):
    dist = build(tmp_path)
    manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["ssr"]["entries"]["ui/App.html"]
    renderer = Renderer(dist)
    result = renderer.render("ui/App.html", {}, request=SSRRequest())
    expected = build_stream_document(dist, renderer, result)
    assert (dist / entry["shell"]).read_text(encoding="utf-8") == expected


def test_program_without_defer_has_no_shell(tmp_path):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/App.html").write_text(
        "<template><p>{{ title }}</p></template>", encoding="utf-8"
    )
    result = Builder({"ssr": True, "html_mode": True, "source_roots": ["ui"]}).build(
        tmp_path
    )
    assert not result["failed"], result["errors"]
    dist = tmp_path / "dist"
    manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["ssr"]["entries"]["ui/App.html"]
    assert entry["program_version"] == 1
    assert "shell" not in entry
    assert entry["deferred"] == []
