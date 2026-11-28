"""Runnable PPR example: a static shell plus one streamed boundary.

Build with ``python app.py --build-only``. Run the server to watch the shell
arrive before the deliberately slow loader finishes. No ASGI framework or Node
is required: the example uses the dependency-free ASGI adapter with uvicorn
only when it is installed.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from teloce.adapters.asgi import STREAM_HEADERS, stream_response
from teloce.build import build_project
from teloce.server import Renderer

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
ENTRY = "ui/App.html"


def build() -> Renderer:
    build_project(
        ROOT,
        DIST,
        options={
                "mode": "production",
                "production": True,
                "html_mode": True,
                "source_roots": ["ui"],
                "ssr": True,
                "ssr_entries": [ENTRY],
                "bundle": False,
                "minify": True,
                "hash_assets": True,
                "clean": True,
                "source_maps": False,
            },
    )
    return Renderer(DIST)


async def load_activity(_shell):
    await asyncio.sleep(0.75)
    return {"rows": ["Shell flushed first", "Then this boundary", "Out of order if needed"]}


def application(renderer: Renderer):
    """An ASGI application; headers are fixed when the shell is flushed."""

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        await stream_response(
            renderer,
            ENTRY,
            {},
            defer={"activity": load_activity},
            timeouts={"activity": 3},
        )(scope, receive, send)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Teloce PPR example")
    parser.add_argument("--build-only", action="store_true", help="Build and exit")
    args = parser.parse_args()
    renderer = build()
    if args.build_only:
        print("Built PPR example with shell:", renderer.entries[ENTRY]["shell"])
        return
    app = application(renderer)
    try:
        import uvicorn
    except ImportError:
        print("Built PPR example; install uvicorn to serve it: pip install uvicorn")
        return
    print("Serving http://127.0.0.1:8000/ with headers:", STREAM_HEADERS)
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
