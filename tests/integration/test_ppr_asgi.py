"""ASGI host adapters: streaming responses and a crawler wait-for-all mode."""

import asyncio

import pytest

from teloce.build import Builder
from teloce.server import Renderer
from teloce.adapters.asgi import (
    STREAM_HEADERS,
    PPRResponse,
    stream_response,
    wait_for_all,
)


def build(tmp_path):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/App.html").write_text(
        '<template><main><h1>Welcome</h1><Defer id="feed"><p>{{ feed }}</p>'
        '<template #fallback><p>Loading</p></template></Defer></main></template>',
        encoding="utf-8",
    )
    result = Builder({"ssr": True, "html_mode": True, "source_roots": ["ui"]}).build(
        tmp_path
    )
    assert not result["failed"], result["errors"]
    return Renderer(tmp_path / "dist")


def test_stream_headers_disable_buffering():
    assert STREAM_HEADERS["content-type"] == "text/html; charset=utf-8"
    assert STREAM_HEADERS["cache-control"] == "no-cache"
    assert STREAM_HEADERS["x-accel-buffering"] == "no"


def test_stream_response_drives_asgi_protocol(tmp_path):
    renderer = build(tmp_path)
    messages = []

    calls = 0

    async def receive():
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"type": "http.request"}
        await asyncio.sleep(10)
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    async def run():
        response = stream_response(
            renderer,
            "ui/App.html",
            {},
            defer={"feed": lambda _: {"feed": "Ready"}},
        )
        await response({"type": "http", "method": "GET", "path": "/"}, receive, send)

    asyncio.run(run())
    start = next(message for message in messages if message["type"] == "http.response.start")
    assert start["status"] == 200
    assert dict(start["headers"])[b"x-accel-buffering"] == b"no"
    body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    assert b"<h1>Welcome</h1>" in body
    assert b"Ready" in body
    assert any(message.get("more_body") for message in messages if message["type"] == "http.response.body")


def test_wait_for_all_returns_a_complete_result(tmp_path):
    renderer = build(tmp_path)
    result = asyncio.run(
        wait_for_all(
            renderer,
            "ui/App.html",
            {},
            defer={"feed": lambda _: {"feed": "Complete"}},
        )
    )
    assert result.html
    assert result.deferred == ("feed",)


def test_ppr_response_is_reusable(tmp_path):
    renderer = build(tmp_path)
    response = PPRResponse(
        renderer, "ui/App.html", {}, defer={"feed": lambda _: {"feed": "OK"}}
    )
    assert callable(response)
