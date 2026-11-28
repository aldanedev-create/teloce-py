"""Real-browser proof that a streamed boundary can hydrate after the shell.

This spike pins the boundary protocol before the compiler and renderer learn
it. It loads the shipped `boundaries.js` module directly, so what it proves is
the code that will ship: fallback first, payload later, one hydration per
boundary, and no dependence on inline script under a strict CSP.
"""

import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

from teloce.cli.server import start_dev_server  # noqa: E402

RUNTIME = Path(__file__).parents[2] / "src" / "teloce" / "runtime"

# A stand-in for a compiled boundary component. It records each hydration and
# binds one click so the test can prove the swapped subtree is live.
COMPONENT = """
export const hydrate = (target, props) => {
  window.__hydrations = (window.__hydrations || 0) + 1;
  window.__props = props;
  window.__target = target;
  const count = props.count && props.count.value ? props.count.value : 0;
  target.setAttribute('data-hydrated-count', String(count));
  for (const button of target.querySelectorAll('button')) {
    button.addEventListener('click', () => {
      window.__clicks = (window.__clicks || 0) + 1;
    });
  }
  return { unmount() {} };
};
"""


def _root(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in ("boundaries.js", "signals.js", "scheduler.js"):
        shutil.copy(RUNTIME / name, dist / name)
    (dist / "Activity.js").write_text(COMPONENT, encoding="utf-8")
    return dist


FALLBACK = '<p class="fallback">Loading activity</p>'


def _boundary(state: str = "pending", props: str = '{"count":{"value":0}}') -> str:
    return (
        f'<div class="region" data-teloce-defer="activity" '
        f'data-teloce-defer-state="{state}">'
        f'<template data-teloce-defer-fallback>{FALLBACK}</template>'
        f'<script type="application/json" data-teloce-defer-props>{props}</script>'
        "</div>"
    )


def _page(script: str, *, csp: str | None = None) -> str:
    policy = f'<meta http-equiv="Content-Security-Policy" content="{csp}">' if csp else ""
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        + policy
        + "</head><body>"
        '<div id="app" data-teloce-ssr="1"><main><h1>Shell</h1>'
        + _boundary()
        + "</main></div>"
        '<script type="module">'
        + script
        + "</script></body></html>"
    )


# The server's late chunk: one inert template plus the module that can mount
# the boundary. Nothing in the payload is executable until the module runs.
CHUNK = """
// A real stream chunk is inert markup parsed by the browser. Under Trusted
// Types that markup must come from the parser, not from innerHTML, so the
// test fetches the same inert template the server sends.
export const chunk = async id => {
  const holder = document.createElement('div');
  holder.style.display = 'none';
  document.body.appendChild(holder);
  const markup = await (await fetch('/payload.html')).text();
  // Trusted Types is opt-in on the page; a host that enables it gives its own
  // module a policy. Falling back keeps the plain-HTML case working.
  holder.innerHTML = window.trustedTypes
    ? window.trustedTypes.createPolicy('teloce-ppr', { createHTML: value => value }).createHTML(markup)
    : markup;
  const payload = holder.querySelector('template');
  holder.remove();
  document.querySelector('#app').appendChild(payload);
  const { registerBoundary } = await import('/boundaries.js');
  const { hydrate } = await import('/Activity.js');
  registerBoundary(id, (props, boundary) => hydrate(boundary, props));
};
"""

PAYLOAD = (
    '<template data-teloce-flush="activity">'
    '<ul class="activity"><li>One</li><li><button>Bump</button></li></ul>'
    "</template>"
)


def _run(tmp_path: Path, page_html: str):
    """Serve one page from a temporary build directory."""
    dist = _root(tmp_path)
    (dist / "chunk.js").write_text(CHUNK, encoding="utf-8")
    (dist / "payload.html").write_text(PAYLOAD, encoding="utf-8")
    (dist / "index.html").write_text(page_html, encoding="utf-8")
    server = start_dev_server("127.0.0.1", 0, dist, hmr=False)
    return server


def test_fallback_is_visible_before_the_payload_arrives(tmp_path):
    from playwright.sync_api import sync_playwright

    server = _run(
        tmp_path,
        _page("import { startBoundaries } from '/boundaries.js'; startBoundaries();"),
    )
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/?no_hmr=1")
            assert page.locator(".fallback").inner_text() == "Loading activity"
            assert page.evaluate("window.__hydrations || 0") == 0
            assert errors == []
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_late_payload_swaps_fallback_and_hydrates_once(tmp_path):
    from playwright.sync_api import sync_playwright

    script = (
        "import { startBoundaries } from '/boundaries.js';"
        "window.ready = startBoundaries();"
        "import('/chunk.js').then(module => { window.chunk = module.chunk; });"
    )
    server = _run(tmp_path, _page(script))
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/?no_hmr=1")
            page.wait_for_function("!!window.chunk", polling=50)
            assert page.locator(".fallback").count() == 1
            # `evaluate` would await this promise; the test wants the swap
            # observed in progress, not after it settles.
            page.evaluate("void chunk('activity')")
            page.wait_for_selector(".activity li")
            assert page.locator(".fallback").count() == 0
            assert page.evaluate("window.__hydrations") == 1
            assert page.get_attribute(".region", "data-teloce-defer-state") == "settled"
            assert page.get_attribute(".region", "data-teloce-defer-hydrated") == "1"
            # The swapped subtree is live and hydrated against its own element.
            assert page.evaluate("window.__target === document.querySelector('.region')")
            assert page.evaluate("window.__props.count.value") == 0
            page.locator(".region button").click()
            assert page.evaluate("window.__clicks") == 1
            # A second delivery must not replace or re-hydrate the subtree.
            page.evaluate("void chunk('activity')")
            page.wait_for_timeout(300)
            assert page.evaluate("window.__hydrations") == 1
            assert page.locator(".activity li").count() == 2
            assert errors == []
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_payload_before_shell_hydration_is_adopted_not_duplicated(tmp_path):
    """A boundary can beat the hydration module; the swap still happens once."""
    from playwright.sync_api import sync_playwright

    page_html = (
        '<!doctype html><html><head><meta charset="utf-8"></head><body>'
        '<div id="app" data-teloce-ssr="1"><main><h1>Shell</h1>'
        + _boundary()
        + "</main></div>"
        # The payload is already in the HTML, before any script runs.
        '<template data-teloce-flush="activity"><ul class="activity"><li>Early</li></ul></template>'
        # An inline module runs while the parser waits, so the payload is
        # already in the document when the module starts.
        '<script type="module">'
        "import { startBoundaries, registerBoundary } from '/boundaries.js';"
        "import { hydrate } from '/Activity.js';"
        "startBoundaries();"
        "registerBoundary('activity', (props, boundary) => hydrate(boundary, props));"
        "</script></body></html>"
    )
    server = _run(tmp_path, page_html)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/?no_hmr=1")
            page.wait_for_selector(".activity li")
            assert page.locator(".fallback").count() == 0
            assert page.locator(".activity li").inner_text() == "Early"
            assert page.evaluate("window.__hydrations") == 1
            assert errors == []
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def _script_hash(source: str) -> str:
    """CSP hash for one inline script, so a strict policy can allow exactly it."""
    import base64
    import hashlib

    digest = hashlib.sha256(source.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


# The development server appends one host-owned inline script; a test page's
# own inline module is the second. Nothing else may run.
DEV_SERVER_SCRIPT = "sha256-tU0OwXDmLVX7a1stwsjd0oKCrw88u72aIGyQCGtZFYs="


def test_boundary_swap_runs_under_a_strict_csp(tmp_path):
    """No inline script: the swap is data plus a nonce-free module import."""
    from playwright.sync_api import sync_playwright

    script = (
        "import { startBoundaries } from '/boundaries.js';"
        "startBoundaries();"
        "import('/chunk.js').then(module => { window.chunk = module.chunk;"
        " setTimeout(() => chunk('activity'), 50); });"
    )
    server = _run(
        tmp_path,
        _page(
            script,
            csp=(
                "script-src 'self' '"
                + DEV_SERVER_SCRIPT
                + "' "
                + _script_hash(script)
                + "; object-src 'none'; base-uri 'none'; require-trusted-types-for 'script'"
            ),
        ),
    )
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
            page.goto(f"http://127.0.0.1:{server.server_port}/?no_hmr=1")
            # Under this policy Playwright's own string evaluation is blocked,
            # so the page drives itself and the test watches the DOM.
            page.wait_for_selector(".activity li")
            assert page.locator(".fallback").count() == 0
            page.locator(".region button").click()
            page.wait_for_selector(".region[data-teloce-defer-hydrated]")
            assert violations == [], violations
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
