"""WSGI streaming helper for Flask, Django and other synchronous hosts.

Most Python web apps still run on WSGI. :meth:`teloce.server.Renderer.stream`
is an async generator, so this adapter drives it from a request thread and
yields plain ``bytes`` chunks that a WSGI server can write as they arrive.
Nothing is imported from Flask or Django: the host owns routing and
middleware, and this module only turns one entry into a WSGI response body.

Headers and the status code are fixed when the first chunk is written. A later
boundary failure is reported in-band, so any header that depends on boundary
data must be decided before that point.

Usage with Flask::

    body = stream_wsgi(renderer, "ui/App.html", {}, defer={"feed": load_feed})
    return Response(body, status=200, headers=dict(body.headers))

Usage with Django::

    body = stream_wsgi(renderer, "ui/App.html", {}, defer={"feed": load_feed})
    response = StreamingHttpResponse(body, status=200)
    for name, value in body.headers:
        response[name] = value
    return response

Each response gets its own event loop on a daemon thread, because a WSGI
loader is usually synchronous and may block. A blocking loader therefore
stalls only its own request, never another one. Per-boundary timeouts apply to
awaitable loaders only; a synchronous loader that blocks cannot be
interrupted, so keep those short or make them ``async``.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import sys
import threading

from teloce.server.renderer import Renderer

# WSGI hosts want a mutable list of ``(name, value)`` string pairs.
STREAM_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}

THREAD_NAME = "teloce-ppr-wsgi"


class _Driver:
    """Pulls chunks from an async generator on a private event loop."""

    def __init__(self, agen, close_timeout=2.0):
        self._agen = agen
        self._close_timeout = close_timeout
        self._closed = False
        self._asyncgens = set()
        self._loop = asyncio.new_event_loop()
        self._started = threading.Event()
        self._thread = threading.Thread(
            target=self._serve, name=THREAD_NAME, daemon=True
        )
        self._thread.start()
        # The loop is queued but not yet running; scheduling is safe as soon as
        # the thread exists, and waiting here keeps failures on the caller.
        self._started.wait(self._close_timeout)

    def _serve(self):
        asyncio.set_event_loop(self._loop)
        # A raw loop does not install the async-generator hooks that
        # ``asyncio.run`` does. Without them a suspended generator is only
        # finalized by the garbage collector, after the loop is closed.
        sys.set_asyncgen_hooks(
            firstiter=self._asyncgens.add, finalizer=self._finalize_asyncgen
        )
        self._started.set()
        try:
            self._loop.run_forever()
        finally:
            sys.set_asyncgen_hooks()
            # run_forever returned: either the consumer is done or it closed
            # early. Cancel whatever is still in flight so the generator's
            # ``finally`` can cancel its loaders.
            pending = asyncio.all_tasks(self._loop)
            for task in pending:
                task.cancel()
            if pending:
                self._loop.run_until_complete(
                    asyncio.gather(*pending, return_exceptions=True)
                )
            # Close the response generator while the loop is still alive so its
            # cleanup (and any loader cancellation) really runs.
            import contextlib
            with contextlib.suppress(Exception):
                self._loop.run_until_complete(self._agen.aclose())
            self._loop.run_until_complete(self._loop.shutdown_asyncgens())
            self._loop.close()

    def _finalize_asyncgen(self, agen):
        if self._loop.is_closed():
            return
        self._loop.create_task(agen.aclose())

    async def _next(self):
        return await self._agen.__anext__()

    def next_chunk(self):
        if self._closed:
            raise StopIteration
        future = asyncio.run_coroutine_threadsafe(self._next(), self._loop)
        try:
            return future.result()
        except StopAsyncIteration:
            self.close()
            raise StopIteration from None
        except concurrent.futures.CancelledError:
            # The loop was stopped from another thread while this chunk was
            # pending: treat it as a disconnect, not as a server error.
            self.close()
            raise StopIteration from None
        except BaseException:
            # A render error ends the stream; release the thread before the
            # host turns the failure into a 500.
            self.close()
            raise

    def close(self):
        """Stop the loop; pending loaders are cancelled by the generator.

        The join is bounded: a synchronous loader that is already running
        cannot be interrupted, so the daemon thread may outlive the response.
        """
        if self._closed:
            return
        self._closed = True
        try:
            self._loop.call_soon_threadsafe(self._loop.stop)
        except RuntimeError:  # loop already closed: the thread has exited
            return
        self._thread.join(self._close_timeout)

    @property
    def alive(self):
        return self._thread.is_alive()


class WSGIStream:
    """A WSGI response body that streams a PPR page.

    Iterate it for ``bytes`` chunks, or hand it to ``Response`` /
    ``StreamingHttpResponse``. Call :meth:`close` (both frameworks do this for
    you) to cancel pending loaders when a client disconnects.
    """

    def __init__(self, renderer: Renderer, entry, context=None, **options):
        self.renderer = renderer
        self.entry = entry
        self.context = context
        self.options = options
        self.status = "200 OK"
        self.headers = list(STREAM_HEADERS.items())
        self._driver = None
        self._closed = False

    def __iter__(self):
        """Iterate the response body as bytes."""
        return self

    def __next__(self):
        if self._closed:
            raise StopIteration
        if self._driver is None:
            self._driver = _Driver(
                self.renderer.stream(self.entry, self.context, **self.options)
            )
        return self._driver.next_chunk()

    def close(self):
        """Cancel pending loaders and release the loop thread."""
        if self._closed:
            return
        self._closed = True
        if self._driver is not None:
            self._driver.close()

    def __del__(self):  # pragma: no cover - interpreter shutdown safety net
        import contextlib
        with contextlib.suppress(Exception):
            self.close()


def stream_wsgi(renderer: Renderer, entry, context=None, **options) -> WSGIStream:
    """Return a WSGI response body that streams one PPR entry."""
    return WSGIStream(renderer, entry, context, **options)


def _run_blocking(coro):
    """Run a coroutine to completion, even from a thread with a live loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    box = {}

    def target():
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as error:  # noqa: BLE001  # pragma: no cover - re-raised below
            box["error"] = error

    thread = threading.Thread(target=target, name=THREAD_NAME, daemon=True)
    thread.start()
    thread.join()
    if "error" in box:  # pragma: no cover - re-raised below
        raise box["error"]
    return box["value"]


def render_all(renderer: Renderer, entry, context=None, **options):
    """Render a page and all of its boundaries before returning.

    Crawlers, PDF exporters and tests need one complete document. This is the
    synchronous twin of :func:`teloce.adapters.asgi.wait_for_all` and uses the
    same loader contracts.
    """
    from teloce.adapters.asgi import wait_for_all

    return _run_blocking(wait_for_all(renderer, entry, context, **options))
