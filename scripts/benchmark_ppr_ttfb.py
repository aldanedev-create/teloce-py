#!/usr/bin/env python3
"""Measure time-to-first-byte for a PPR shell versus a complete render.

Builds a small two-boundary app in a temporary directory and prints when the
shell and each boundary are yielded. No framework or browser is required.

    python scripts/benchmark_ppr_ttfb.py
"""

from __future__ import annotations

import asyncio
import tempfile
import time
from pathlib import Path

from teloce.build import Builder
from teloce.server import Renderer


SOURCE = """<template><main><h1>TTFB</h1>
<Defer id="fast"><p>Fast</p><template #fallback><p>Wait</p></template></Defer>
<Defer id="slow"><p>Slow</p><template #fallback><p>Wait</p></template></Defer>
</main></template>"""


def make_renderer(root: Path) -> Renderer:
    (root / "ui").mkdir()
    (root / "ui/App.html").write_text(SOURCE, encoding="utf-8")
    result = Builder({"ssr": True, "html_mode": True, "source_roots": ["ui"]}).build(
        root
    )
    assert not result["failed"], result["errors"]
    return Renderer(root / "dist")


async def measure(renderer: Renderer, delay: float = 0.1):
    async def slow(_scope):
        await asyncio.sleep(delay)
        return {}

    async def fast(_scope):
        return {}

    started = time.monotonic()
    events = []
    async for chunk in renderer.stream(
        "ui/App.html", {}, defer={"fast": fast, "slow": slow}, timeouts={"slow": 2}
    ):
        text = chunk.decode()
        kind = "shell" if "<!doctype html>" in text else "boundary"
        events.append((kind, time.monotonic() - started, len(chunk)))
    return events


def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        renderer = make_renderer(Path(directory))
        complete_start = time.monotonic()
        # A non-streaming host waits for the loader before its first byte.
        asyncio.run(asyncio.sleep(delay if (delay := 0.1) else 0))
        renderer.render("ui/App.html", {})
        complete = time.monotonic() - complete_start
        for kind, when, size in asyncio.run(measure(renderer)):
            print(f"{kind:8s} +{when * 1000:7.1f} ms  {size:6d} bytes")
        print(f"{'full':8s} +{complete * 1000:7.1f} ms  (loader waited before first byte)")


if __name__ == "__main__":
    main()
