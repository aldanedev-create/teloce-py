"""WSGI host adapters: Flask, Django and a plain iterator.

These tests drive the adapter the way a WSGI server does: pull a chunk, write
it, and close the iterator on disconnect.
"""

import asyncio
import threading
import time

import pytest

from teloce.adapters.wsgi import (
    STREAM_HEADERS,
    THREAD_NAME,
    render_all,
    stream_wsgi,
)
from teloce.build import Builder
from teloce.server import Renderer

SOURCE = (
    '<template><main><h1>{{ title }}</h1><Defer id="feed"><p>{{ feed }}</p>'
    "<template #fallback><p>Loading</p></template>"
    '<template #error><p>Failed</p></template></Defer></main></template>'
)


def build(tmp_path, source=SOURCE):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/App.html").write_text(source, encoding="utf-8")
    result = Builder({"ssr": True, "html_mode": True, "source_roots": ["ui"]}).build(
        tmp_path
    )
    assert not result["failed"], result["errors"]
    return Renderer(tmp_path / "dist")


def loaders():
    """A blocking sync loader and a fast async one."""

    def slow(_props):
        time.sleep(0.3)
        return {"feed": "Ready"}

    return {"feed": slow}


def test_stream_headers_disable_buffering():
    assert STREAM_HEADERS["Content-Type"] == "text/html; charset=utf-8"
    assert STREAM_HEADERS["Cache-Control"] == "no-cache"
    assert STREAM_HEADERS["X-Accel-Buffering"] == "no"


def test_shell_arrives_before_a_blocking_loader_finishes(tmp_path):
    """A sync loader must not delay the shell: that is the whole point of PPR."""
    renderer = build(tmp_path)
    body = stream_wsgi(renderer, "ui/App.html", {"title": "Home"}, defer=loaders())
    started = time.monotonic()
    first = next(body)
    first_at = time.monotonic() - started
    assert first_at < 0.2, first_at
    assert b"Loading" in first
    assert b"Ready" not in first

    rest = b"".join(body)
    assert b"Ready" in rest
    body.close()


def test_close_cancels_pending_loaders_and_stops_the_thread(tmp_path):
    renderer = build(tmp_path)
    cancelled = threading.Event()

    async def hanging(_props):
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return {"feed": "never"}

    body = stream_wsgi(renderer, "ui/App.html", {"title": "Home"}, defer={"feed": hanging})
    assert b"Loading" in next(body)
    body.close()

    assert cancelled.wait(2), "pending loader was not cancelled"
    names = [thread.name for thread in threading.enumerate()]
    assert THREAD_NAME not in names


def test_close_is_idempotent_and_safe_before_iteration(tmp_path):
    renderer = build(tmp_path)
    body = stream_wsgi(renderer, "ui/App.html", {}, defer=loaders())
    body.close()
    body.close()
    with pytest.raises(StopIteration):
        next(body)


def test_loader_error_renders_the_error_fallback_in_band(tmp_path):
    renderer = build(tmp_path)

    def boom(_props):
        raise RuntimeError("database down")

    body = stream_wsgi(renderer, "ui/App.html", {"title": "Home"}, defer={"feed": boom})
    first = next(body)
    rest = b"".join(body)
    body.close()
    assert b"Loading" in first
    assert b"Failed" in rest
    assert b"data-teloce-defer-error" in rest


def test_render_all_returns_a_complete_document(tmp_path):
    renderer = build(tmp_path)
    result = render_all(renderer, "ui/App.html", {"title": "Home"}, defer=loaders())
    assert "<!doctype html>" in result.html
    assert "Ready" in result.html
    assert result.html.count('data-teloce-flush="feed"') == 1
    assert result.deferred == ("feed",)


def test_render_all_works_inside_a_running_loop(tmp_path):
    """Django async views call sync code from a thread with a live loop."""
    renderer = build(tmp_path)

    async def run():
        return render_all(renderer, "ui/App.html", {"title": "Home"}, defer=loaders())

    result = asyncio.run(run())
    assert "Ready" in result.html


def test_flask_response_streams_chunk_by_chunk(tmp_path):
    flask = pytest.importorskip("flask")
    renderer = build(tmp_path)
    app = flask.Flask(__name__)

    @app.get("/")
    def index():
        body = stream_wsgi(renderer, "ui/App.html", {"title": "Home"}, defer=loaders())
        return flask.Response(body, status=200, headers=dict(body.headers))

    client = app.test_client()
    response = client.get("/", buffered=False)
    assert response.status_code == 200
    assert response.headers["X-Accel-Buffering"] == "no"

    chunks = list(response.response)
    assert chunks, "no chunks were streamed"
    assert b"Loading" in chunks[0]
    assert b"Ready" not in chunks[0]
    assert b"Ready" in b"".join(chunks[1:])
    response.close()


def test_django_streaming_response_accepts_the_body(tmp_path):
    pytest.importorskip("django")
    from django.conf import settings

    if not settings.configured:
        settings.configure(DEBUG=True, DEFAULT_CHARSET="utf-8", SECRET_KEY="test")
    from django.http import StreamingHttpResponse

    renderer = build(tmp_path)
    body = stream_wsgi(renderer, "ui/App.html", {"title": "Home"}, defer=loaders())
    response = StreamingHttpResponse(body, status=200)
    for name, value in body.headers:
        response[name] = value
    assert response["X-Accel-Buffering"] == "no"

    chunks = list(response.streaming_content)
    assert b"Loading" in chunks[0]
    assert b"Ready" in b"".join(chunks)
    response.close()
    assert THREAD_NAME not in [thread.name for thread in threading.enumerate()]


def test_hard_error_releases_the_loop_thread(tmp_path):
    """Non-JSON loader data aborts the stream; the worker must not leak."""
    renderer = build(tmp_path)
    body = stream_wsgi(
        renderer, "ui/App.html", {"title": "Home"}, defer={"feed": lambda _: {"feed": object()}}
    )
    assert b"Loading" in next(body)
    with pytest.raises((ValueError, TypeError)):
        next(body)
    assert THREAD_NAME not in [thread.name for thread in threading.enumerate()]
