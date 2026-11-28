"""Freshness: revalidation windows, Cache-Control, ETags and cache safety."""

import json

import pytest

from teloce.build import Builder
from teloce.server import Renderer, SSRRequest, SSRCompileError, compile_program
from teloce.server.freshness import (
    cache_control,
    etag,
    is_not_modified,
    revalidate,
)


def build(tmp_path):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/App.html").write_text(
        "<template><p>{{ title }}</p></template>", encoding="utf-8"
    )
    result = Builder({"ssr": True, "html_mode": True, "source_roots": ["ui"]}).build(
        tmp_path
    )
    assert not result["failed"], result["errors"]
    return Renderer(tmp_path / "dist", cache_size=8, cache_ttl=1)


def test_cache_control_helper():
    assert cache_control(max_age=0) == "no-cache"
    assert cache_control(max_age=60, s_maxage=3600) == (
        "public, max-age=60, s-maxage=3600"
    )
    assert "must-revalidate" in cache_control(max_age=10, must_revalidate=True)
    assert "stale-while-revalidate" in cache_control(stale_while_revalidate=30)


def test_etag_is_stable_and_quoted():
    first = etag(b"hello")
    assert first == etag("hello")
    assert first.startswith('"') and first.endswith('"')
    assert first != etag("other")


def test_is_not_modified_handles_weak_and_strong_etags():
    tag = etag("body")
    assert is_not_modified({"if-none-match": tag}, tag)
    assert is_not_modified({"if-none-match": "W/" + tag}, tag)
    assert not is_not_modified({"if-none-match": '"other"'}, tag)
    assert not is_not_modified({}, tag)


def test_revalidate_returns_fresh_cached_result_until_ttl(tmp_path):
    renderer = build(tmp_path)
    first = revalidate(renderer, "ui/App.html", {"title": "One"}, ttl=60)
    second = revalidate(renderer, "ui/App.html", {"title": "One"}, ttl=60)
    assert first.html == second.html
    assert renderer.render("ui/App.html", {"title": "One"}) is first


def test_revalidate_invalidates_entry_on_demand(tmp_path):
    renderer = build(tmp_path)
    first = revalidate(renderer, "ui/App.html", {"title": "One"})
    renderer.clear_cache("ui/App.html")
    second = revalidate(renderer, "ui/App.html", {"title": "Two"})
    assert second.html == "<p>Two</p>"
    assert second is not first


def test_cached_shell_rejects_request_derived_data(tmp_path):
    program = compile_program(
        "<template><p>{{ request.path }}</p></template>",
        "App.html",
        cacheable=True,
    )
    with pytest.raises(SSRCompileError) as failure:
        compile_program(
            "<template><Defer id=\"a\"><p>{{ request.headers }}</p></Defer></template>",
            "App.html",
            cacheable=True,
        )
    assert failure.value.diagnostic["code"] == "SSR_DEFER_CACHE"
    assert program["cacheable"] is True


def test_revalidate_refuses_request_data_for_cacheable_shell(tmp_path):
    renderer = build(tmp_path)
    with pytest.raises(ValueError, match="cacheable"):
        revalidate(
            renderer,
            "ui/App.html",
            {},
            request=SSRRequest(path="/secret"),
            cacheable=True,
        )
