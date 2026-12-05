"""The error overlay in a real browser, served by the real dev server."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from teloce.build.builder import Builder
from teloce.cli import server as server_module
from teloce.cli.server import start_dev_server

pytestmark = pytest.mark.skipif(os.environ.get("TELOCE_BROWSER_TESTS") != "1", reason="Set TELOCE_BROWSER_TESTS=1")

INDEX = (
    '<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div>'
    "<script type=\"module\">import { mount } from \"{{ url_for('static', filename='js/App.js') }}\"; window.app = mount(\"#app\");</script>"
    "</body></html>"
)
HEALTHY = (
    '<template><main><h1>{{ title }}</h1><button id="inc" @click="count++">count {{ count }}</button></main></template>\n'
    '<script>\nexport default { data() { return { title: "Healthy", count: 0 }; } };\n</script>\n'
)
HOSTILE = '<img src=x onerror="window.__xss=1">'
FAULTY = (
    '<template><main><h1>{{ a + }}</h1><button id="boom" @click="boom()">go</button></main></template>\n'
    "<script>\nexport default { data() { return { a: 1 }; }, methods: { boom() { throw new Error('"
    + HOSTILE.replace("'", "\\'") + " failed'); } } };\n</script>\n"
)

OVERLAY_STATE = """() => {
  const host = document.querySelector('teloce-error-overlay');
  if (!host) return { present: false };
  const root = host.shadowRoot;
  const pick = selector => (root.querySelector(selector) || {}).textContent || null;
  return { present: true, hidden: host.hidden, title: pick('h1'), message: pick('.message'), meta: pick('.meta'),
           expression: pick('.expr'), pill: pick('.pill'), images: root.querySelectorAll('img').length };
}"""


def _build(root: Path, source: str) -> Path:
    (root / "static/js").mkdir(parents=True, exist_ok=True)
    (root / "templates").mkdir(exist_ok=True)
    (root / "templates/index.html").write_text(INDEX)
    (root / "static/js/App.vel").write_text(source)
    builder = Builder({"dev": True, "source_maps": False, "incremental": False, "clean": True, "static_dir": "static"})
    try:
        builder.build(root, root / "dist")
    finally:
        builder.close()
    return root / "dist"


@pytest.fixture
def browser():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(args=["--no-sandbox"])
        yield instance
        instance.close()


@pytest.fixture
def serve():
    servers = []

    def start(directory):
        server = start_dev_server("127.0.0.1", 0, directory)
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}/", server

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _wait(page, expression, timeout=8000):
    page.wait_for_function(expression, timeout=timeout)


def test_a_build_error_appears_over_the_live_page_and_clears_on_the_next_good_build(tmp_path, browser, serve):
    url, server = serve(_build(tmp_path, HEALTHY))
    page = browser.new_page()
    page.goto(url)
    page.wait_for_selector("#inc")
    assert page.evaluate(OVERLAY_STATE)["hidden"] is True
    page.click("#inc")
    page.evaluate("window.__marker = 'kept'")

    server.notify_build_error([{"file": "static/js/App.vel", "message": "Missing closing tag </h1>", "code": "E1001", "suggestions": ["Close it"], "notes": []}])
    _wait(page, "document.querySelector('teloce-error-overlay') && !document.querySelector('teloce-error-overlay').hidden")
    state = page.evaluate(OVERLAY_STATE)
    assert (state["title"], state["message"]) == ("Build error", "Missing closing tag </h1>")
    assert page.evaluate("window.__marker") == "kept" and page.inner_text("#inc") == "count 1", "a build error must not reload the page"

    server.notify_reload()
    _wait(page, "document.querySelector('teloce-error-overlay').hidden === true")
    page.wait_for_selector("#inc")


def test_an_error_on_the_first_render_is_captured_and_hostile_text_stays_text(tmp_path, browser, serve):
    url, _ = serve(_build(tmp_path, FAULTY))
    page = browser.new_page()
    page.goto(url)
    page.wait_for_selector("#boom")
    _wait(page, "document.querySelector('teloce-error-overlay') && !document.querySelector('teloce-error-overlay').hidden")
    state = page.evaluate(OVERLAY_STATE)
    assert state["title"] == "Runtime error" and state["expression"] == "Expression: a +"
    assert "expression" in state["meta"] and "static/js/App.vel" in state["meta"]

    page.keyboard.press("Escape")  # the overlay is modal: it covers the page until dismissed
    page.click("#boom")
    _wait(page, f"document.querySelector('teloce-error-overlay').shadowRoot.textContent.includes('{HOSTILE[:10]}')")
    assert page.evaluate("window.__xss") is None
    assert page.evaluate(OVERLAY_STATE)["images"] == 0


def test_escape_collapses_to_a_badge_that_reopens(tmp_path, browser, serve):
    url, _ = serve(_build(tmp_path, FAULTY))
    page = browser.new_page()
    page.goto(url)
    _wait(page, "document.querySelector('teloce-error-overlay') && !document.querySelector('teloce-error-overlay').hidden")
    page.keyboard.press("Escape")
    assert page.evaluate(OVERLAY_STATE)["pill"] == "⚠ 1 error"
    page.locator("teloce-error-overlay >> .pill").click()
    assert page.evaluate(OVERLAY_STATE)["title"] == "Runtime error"


def test_errors_present_before_the_page_opens_are_shown_even_with_no_page_built(tmp_path, browser, serve):
    url, server = serve(tmp_path)
    server.set_build_errors([{"file": "static/js/App.vel", "message": "Component import not found", "code": None, "suggestions": [], "notes": []}])
    page = browser.new_page()
    response = page.goto(url)
    assert response.status == 200
    _wait(page, "document.querySelector('teloce-error-overlay') && !document.querySelector('teloce-error-overlay').hidden")
    assert page.evaluate(OVERLAY_STATE)["message"] == "Component import not found"


def test_an_idle_page_is_not_reloaded_by_the_keepalive(tmp_path, browser, serve, monkeypatch):
    monkeypatch.setattr(server_module, "KEEPALIVE_SECONDS", 0.2)
    url, _ = serve(_build(tmp_path, HEALTHY))
    page = browser.new_page()
    page.add_init_script("sessionStorage.loads = String((Number(sessionStorage.loads) || 0) + 1)")
    component_requests = []
    page.on("request", lambda request: component_requests.append(request.url) if "/static/js/App.js" in request.url else None)
    page.goto(url)
    page.wait_for_selector("#inc")
    time.sleep(1.5)  # several keepalives; the old client treated each one as a reload
    # A Teloce page hot-reloads by re-importing its modules rather than navigating, so count both signs.
    assert page.evaluate("sessionStorage.loads") == "1", "the page navigated"
    assert len(component_requests) == 1, f"the component was re-imported: {component_requests}"
