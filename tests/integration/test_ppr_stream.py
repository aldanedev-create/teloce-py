"""Renderer.stream(): progressive bytes, concurrency, timeouts and limits."""

import asyncio
import time
import json

import pytest

from teloce.build import Builder
from teloce.server import Renderer

SOURCE = """<template><main>
<h1>{{ title }}</h1>
<Defer id="fast"><p class="fast">{{ fast }}</p></Defer>
<Defer id="slow"><p class="slow">{{ slow }}</p><template #fallback><p class="fallback">Loading slow</p></template><template #error><p class="failed">Slow failed</p></template></Defer>
</main></template>"""


def build(tmp_path, source=SOURCE):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/App.html").write_text(source, encoding="utf-8")
    result = Builder({"ssr": True, "html_mode": True, "source_roots": ["ui"]}).build(
        tmp_path
    )
    assert not result["failed"], result["errors"]
    return Renderer(tmp_path / "dist")


async def collect(stream, limit=None):
    chunks = []
    async for chunk in stream:
        chunks.append(chunk)
        if limit is not None and len(chunks) >= limit:
            break
    return chunks


def text(chunks):
    return b"".join(chunks).decode("utf-8")


def test_shell_flushes_before_a_slow_loader_finishes(tmp_path):
    renderer = build(tmp_path)
    started = asyncio.Event()

    async def slow(_props):
        started.set()
        await asyncio.sleep(0.2)
        return {"slow": "Done"}

    async def run():
        return await collect(
            renderer.stream(
                "ui/App.html",
                {"title": "Home"},
                defer={"slow": slow},
            ),
            limit=1,
        )

    chunks = asyncio.run(run())
    first = text(chunks)
    assert "<!doctype html>" in first
    assert 'data-teloce-defer="slow"' in first
    assert 'data-teloce-defer-state="pending"' in first
    assert "<p class=\"fallback\">" in first
    assert "Done" not in first
    assert all(isinstance(chunk, bytes) for chunk in chunks)


def test_boundaries_flush_in_completion_order_with_their_own_props(tmp_path):
    renderer = build(tmp_path)
    gate = asyncio.Event()

    async def slow(_props):
        await gate.wait()
        return {"slow": "Late"}

    async def fast(_props):
        return {"fast": "Early"}

    async def run():
        stream = renderer.stream(
            "ui/App.html",
            {"title": "Home"},
            defer={"slow": slow, "fast": fast},
        )
        chunks = [await stream.__anext__()]
        gate.set()
        async for chunk in stream:
            chunks.append(chunk)
        return chunks

    chunks = asyncio.run(run())
    document = text(chunks)
    assert document.index('data-teloce-flush="fast"') < document.index(
        'data-teloce-flush="slow"'
    )
    assert '<p class="fast">Early</p>' in document
    assert '<p class="slow">Late</p>' in document
    # A loader's result is scoped to its boundary, never in the page props.
    assert "Early" not in chunks[0].decode()
    assert '"fast"' not in document.split('id="app"')[0]


def test_boundary_timeout_renders_the_error_fallback(tmp_path):
    renderer = build(tmp_path)

    async def never(_props):
        await asyncio.sleep(5)
        return {"slow": "Too late"}

    async def run():
        return await collect(
            renderer.stream(
                "ui/App.html",
                {"title": "Home"},
                defer={"slow": never},
                timeouts={"slow": 0.01},
            )
        )

    document = text(asyncio.run(run()))
    assert 'data-teloce-defer-error=""' in document
    assert '<p class="failed">Slow failed</p>' in document
    assert "Too late" not in document


def test_boundary_error_renders_the_error_fallback(tmp_path):
    renderer = build(tmp_path)

    async def broken(_props):
        raise RuntimeError("loader exploded")

    document = text(
        asyncio.run(
            collect(
                renderer.stream(
                    "ui/App.html", {"title": "Home"}, defer={"slow": broken}, timeouts={"slow": 1}
                )
            )
        )
    )
    assert '<p class="failed">Slow failed</p>' in document
    assert "loader exploded" not in document


def test_boundary_without_error_template_is_hidden_on_failure(tmp_path):
    renderer = build(
        tmp_path,
        '<template><Defer id="only"><p>{{ value }}</p></Defer></template>',
    )

    async def broken(_props):
        raise RuntimeError("no fallback")

    document = text(
        asyncio.run(
            collect(
                renderer.stream(
                    "ui/App.html", {}, defer={"only": broken}, timeouts={"only": 1}
                )
            )
        )
    )
    assert "data-teloce-defer-hidden" in document
    assert "no fallback" not in document


def test_disconnect_cancels_pending_loaders(tmp_path):
    renderer = build(tmp_path)
    cancelled = []
    started = asyncio.Event()

    async def slow(_props):
        started.set()
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return {"slow": "Done"}

    async def run():
        stream = renderer.stream(
            "ui/App.html", {"title": "Home"}, defer={"slow": slow}, timeouts={"slow": 5}
        )
        await stream.__anext__()
        await started.wait()
        await stream.aclose()
        await asyncio.sleep(0)

    asyncio.run(run())
    assert cancelled == [True]


def test_loader_concurrency_is_capped(tmp_path):
    renderer = build(
        tmp_path,
        '<template><Defer id="a"><p>a</p></Defer><Defer id="b"><p>b</p></Defer><Defer id="c"><p>c</p></Defer></template>',
    )
    active = 0
    peak = 0

    async def loader(_props):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return {}

    document = text(
        asyncio.run(
            collect(
                renderer.stream(
                    "ui/App.html",
                    {},
                    defer={"a": loader, "b": loader, "c": loader},
                    loader_concurrency=1,
                )
            )
        )
    )
    assert peak == 1
    assert document.count("data-teloce-flush=") == 3


def test_per_boundary_output_cap(tmp_path):
    renderer = build(
        tmp_path,
        '<template><Defer id="big"><p>{{ value }}</p></Defer></template>',
    )
    renderer.max_boundary_output = 20

    async def loader(_props):
        return {"value": "x" * 100}

    async def run():
        await collect(
            renderer.stream("ui/App.html", {}, defer={"big": loader}, timeouts={"big": 1})
        )

    with pytest.raises(ValueError, match="boundary output"):
        asyncio.run(run())


def test_total_output_cap(tmp_path):
    renderer = build(tmp_path)
    renderer.max_output = 60

    async def loader(_props):
        return {"slow": "x" * 100}

    async def run():
        await collect(
            renderer.stream(
                "ui/App.html", {"title": "Home"}, defer={"slow": loader}, timeouts={"slow": 1}
            )
        )

    with pytest.raises(ValueError, match="output limit"):
        asyncio.run(run())


def test_loader_data_goes_through_public_data(tmp_path):
    renderer = build(
        tmp_path,
        '<template><Defer id="only"><p>{{ value }}</p></Defer></template>',
    )

    async def loader(_props):
        return {"value": object()}

    async def run():
        await collect(
            renderer.stream(
                "ui/App.html", {"title": "Home"}, defer={"only": loader}, timeouts={"only": 1}
            )
        )

    with pytest.raises(ValueError, match="public data"):
        asyncio.run(run())


def test_stream_requires_a_deferred_program(tmp_path):
    renderer = build(tmp_path, "<template><p>{{ title }}</p></template>")

    async def run():
        return await collect(renderer.stream("ui/App.html", {"title": "Home"}, defer={}))

    assert asyncio.run(run())


def test_unknown_boundary_id_is_rejected(tmp_path):
    renderer = build(tmp_path)

    async def loader(_props):
        return {}

    async def run():
        await collect(renderer.stream("ui/App.html", {"title": "Home"}, defer={"missing": loader}))

    with pytest.raises(ValueError, match="Unknown deferred boundary"):
        asyncio.run(run())


def test_render_stream_is_unchanged(tmp_path):
    """The compatibility helper still slices a finished HTML string."""
    renderer = build(tmp_path, "<template><p>{{ x }}</p></template>")

    async def run():
        return [
            chunk
            async for chunk in renderer.render_stream(
                "ui/App.html", {"x": "a" * 20}, chunk_size=8
            )
        ]

    chunks = asyncio.run(run())
    assert all(0 < len(chunk) <= 8 for chunk in chunks)
    assert "".join(chunks) == "<p>" + "a" * 20 + "</p>"


def test_blocking_sync_loader_does_not_stall_the_shell(tmp_path):
    """A sync loader may block; it must not delay the shell or other streams."""
    renderer = build(tmp_path)

    def blocking(_props):
        time.sleep(0.4)
        return {"slow": "Done"}

    async def fast(_props):
        return {"slow": "Fast"}

    async def run():
        blocked = renderer.stream("ui/App.html", {"title": "A"}, defer={"slow": blocking})
        await blocked.__anext__()
        other = renderer.stream("ui/App.html", {"title": "B"}, defer={"slow": fast})
        started = time.monotonic()
        # A task hop lets the loop start the blocking loader first, which is
        # what a real server does between two requests.
        first = await asyncio.create_task(other.__anext__())
        elapsed = time.monotonic() - started
        await blocked.aclose()
        await other.aclose()
        return first, elapsed

    first, elapsed = asyncio.run(run())
    assert "B" in first.decode() or "Loading slow" in first.decode()
    assert elapsed < 0.2, elapsed
