"""ASGI streaming helper for any framework that speaks the ASGI protocol.

Works with FastAPI, Starlette and Flaxon without importing any of them. The
host owns routing and middleware; this adapter only turns a
:meth:`teloce.server.Renderer.stream` into an ASGI response.

Headers and the status code are fixed when the first chunk is sent. A later
boundary failure is reported in-band, so any header that depends on boundary
data must be decided before that point.
"""

from __future__ import annotations

from teloce.server.renderer import Renderer

# Lower-case header names, ready for an ASGI start message.
STREAM_HEADERS = {
    "content-type": "text/html; charset=utf-8",
    "cache-control": "no-cache",
    "x-accel-buffering": "no",
}


class PPRResponse:
    """A callable ASGI response that streams a rendered page."""

    def __init__(self, renderer: Renderer, entry, context=None, **options):
        self.renderer = renderer
        self.entry = entry
        self.context = context
        self.options = options
        self.headers = dict(STREAM_HEADERS)

    async def __call__(self, scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (name.encode("latin-1"), value.encode("latin-1"))
                    for name, value in self.headers.items()
                ],
            }
        )
        disconnected = False

        async def watch_disconnect():
            nonlocal disconnected
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    disconnected = True
                    return

        watcher = __import__("asyncio").create_task(watch_disconnect())
        try:
            async for chunk in self.renderer.stream(
                self.entry, self.context, **self.options
            ):
                if disconnected:
                    break
                await send(
                    {
                        "type": "http.response.body",
                        "body": chunk,
                        "more_body": True,
                    }
                )
            if not disconnected:
                await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            watcher.cancel()
            try:
                await watcher
            except __import__("asyncio").CancelledError:
                pass


def stream_response(renderer: Renderer, entry, context=None, **options):
    """Return an ASGI application that streams one PPR entry."""
    return PPRResponse(renderer, entry, context, **options)


async def wait_for_all(renderer: Renderer, entry, context=None, **options):
    """Render a page and all of its boundaries before returning.

    Crawlers and static exporters need one complete document. This uses the
    same loader contracts as streaming, but buffers the result.
    """
    chunks = []
    async for chunk in renderer.stream(entry, context, **options):
        chunks.append(chunk)
    from dataclasses import replace

    from teloce.server.renderer import RenderResult

    shell = renderer.render(entry, context or {})
    return replace(
        shell,
        html=b"".join(chunks).decode("utf-8"),
        deferred=tuple(renderer.deferred_ids(entry)),
    )
