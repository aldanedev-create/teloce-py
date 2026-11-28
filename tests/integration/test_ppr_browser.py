"""Real-browser PPR: a streamed shell, late boundaries, one hydration each."""

import http.server
import json
import threading

import pytest

pytest.importorskip("playwright.sync_api")

from teloce.build import Builder  # noqa: E402
from teloce.server import Renderer, SSRRequest  # noqa: E402

SOURCE = """<template><main>
<h1>{{ title }}</h1>
<Defer id="slow"><p class="slow">{{ slow }}</p><template #fallback><p class="fallback">Loading slow</p></template><template #error><p class="failed">Slow failed</p></template></Defer>
<Defer id="fast"><p class="fast">{{ fast }}</p><template #fallback><p class="fallback">Loading fast</p></template></Defer>
</main></template><script>export default {data(){return {title:'Default',slow:'',fast:''}}}</script>"""


NONCE = "ppr-nonce-123"


def build_app(tmp_path):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/App.html").write_text(SOURCE, encoding="utf-8")
    result = Builder({"ssr": True, "html_mode": True, "source_roots": ["ui"]}).build(
        tmp_path
    )
    assert not result["failed"], result["errors"]
    import shutil
    from pathlib import Path

    runtime = Path(__file__).parents[2] / "src/teloce/runtime/boundaries.js"
    shutil.copy(runtime, tmp_path / "dist" / "boundaries.js")
    return Renderer(tmp_path / "dist")


class StreamHandler(http.server.SimpleHTTPRequestHandler):
    renderer = None
    delay = 0.15
    csp = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(self.renderer.root), **kwargs)

    def do_GET(self):  # noqa: N802
        if self.path.split("?")[0] not in {"/", "/index.html"}:
            return super().do_GET()
        import asyncio
        import time

        renderer = self.renderer
        gate = threading.Event()
        hold = "hold=1" in self.path

        async def slow(_props):
            gate.wait(timeout=5)
            return {"slow": "Slow ready"}

        async def fast(_props):
            return {"fast": "Fast ready"}

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if self.csp:
            self.send_header(
                "Content-Security-Policy",
                "script-src 'self' 'nonce-" + NONCE + "'; object-src 'none'; base-uri 'none'",
            )
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        async def stream():
            request = SSRRequest(path="/", csp_nonce=NONCE if self.csp else None)
            index = 0
            async for chunk in renderer.stream(
                "ui/App.html",
                {"title": "Streamed"},
                defer={"slow": slow, "fast": fast},
                request=request,
                timeouts={"slow": 3, "fast": 1},
            ):
                self.wfile.write(chunk)
                self.wfile.flush()
                if index == 0 and hold:
                    # Write the shell, then keep the response open until the
                    # test has observed the fallback. No loader data is sent.
                    self.wfile.flush()
                    waiter = threading.Thread(target=lambda: (time.sleep(30), gate.set()), daemon=True)
                    waiter.start()
                    self.server.release = gate.set
                elif index == 0:
                    time.sleep(self.delay)
                    gate.set()
                index += 1
            gate.set()

        try:
            asyncio.run(stream())
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt, *args):
        pass


def serve(renderer, *, csp=False):
    handler = type("Handler", (StreamHandler,), {"renderer": renderer, "csp": csp})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_shell_arrives_before_the_slow_boundary_in_a_browser(tmp_path):
    from playwright.sync_api import sync_playwright

    renderer = build_app(tmp_path)
    server = serve(renderer)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            # A blocking fetch keeps the document open: the shell has arrived,
            # but the streamed chunks have not. The fallback must be visible.
            page.goto(
                f"http://127.0.0.1:{server.server_port}/?hold=1",
                wait_until="commit",
            )
            page.wait_for_selector("h1", timeout=5000)
            shell = page.content()
            assert page.locator("h1").inner_text() == "Streamed"
            # The shell carries an inert fallback for each boundary, and no
            # loader result has been flushed yet.
            assert '<template data-teloce-defer-fallback=""' in shell
            assert 'data-teloce-defer-state="pending"' in shell
            assert "Slow ready" not in shell and "Fast ready" not in shell
            assert errors == [], errors
            server.release()
            page.wait_for_selector(".fast", timeout=5000)
            assert page.locator(".fast").inner_text() == "Fast ready"
            page.wait_for_selector(".slow", timeout=5000)
            assert page.locator(".slow").inner_text() == "Slow ready"
            assert errors == [], errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_boundaries_hydrate_once_with_their_own_data(tmp_path):
    from playwright.sync_api import sync_playwright

    renderer = build_app(tmp_path)
    document = None
    # Instrument the boundary runtime in the served bundle so the test can
    # count hydrations without changing production code.
    runtime = renderer.root / "boundaries.js"
    patched = runtime.read_text(encoding="utf-8")
    patched = patched.replace(
        "hydrate(props, boundary);",
        "hydrate(props, boundary);\n    (globalThis.__hydratedIds ||= []).push(id);",
    )
    runtime.write_text(patched, encoding="utf-8")
    server = serve(renderer)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="commit")
            page.wait_for_selector(".slow", timeout=5000)
            page.wait_for_timeout(300)
            hydrated = page.evaluate("globalThis.__hydratedIds || []")
            assert sorted(hydrated) == ["fast", "slow"], hydrated
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_streamed_boundaries_work_under_a_strict_csp(tmp_path):
    from playwright.sync_api import sync_playwright

    renderer = build_app(tmp_path)
    server = serve(renderer, csp=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            violations = []
            page.on(
                "console",
                lambda message: violations.append(message.text)
                if "Content Security Policy" in message.text
                else None,
            )
            page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="commit")
            page.wait_for_selector(".slow", timeout=5000)
            assert page.locator(".slow").inner_text() == "Slow ready"
            assert page.locator(".fast").inner_text() == "Fast ready"
            assert violations == [], violations
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
