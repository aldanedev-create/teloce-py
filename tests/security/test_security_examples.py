"""Keep the bundled examples aligned with the security hardening features."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import re
import shutil
import sys
import threading
from pathlib import Path

import pytest

from teloce.build import build_project
from teloce.compiler.security import analyze_source

ROOT = Path(__file__).parents[2]
EXAMPLES = ROOT / "examples"
SECURITY_EXAMPLE = EXAMPLES / "security"
SOURCE_SUFFIXES = {".vel", ".html", ".htm", ".js", ".mjs", ".cjs", ".ts", ".tsx"}


def _example_sources() -> list[Path]:
    files: list[Path] = []
    for path in sorted(EXAMPLES.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
            continue
        if any(part in {"dist", "node_modules", "__pycache__", ".test-dist"} for part in path.parts):
            continue
        files.append(path)
    return files


def test_every_example_source_has_no_unsuppressed_security_findings():
    findings = []
    for path in _example_sources():
        text = path.read_text(encoding="utf-8")
        file_findings, _ = analyze_source(text, path.relative_to(ROOT).as_posix())
        for finding in file_findings:
            findings.append(f"{path.relative_to(ROOT)}:{finding.line}: {finding.code} {finding.message}")
    assert not findings, "Examples have unsuppressed security diagnostics:\n" + "\n".join(findings)


def test_security_example_builds_strict_and_writes_report(tmp_path: Path):
    project = tmp_path / "security"
    shutil.copytree(SECURITY_EXAMPLE, project, ignore=shutil.ignore_patterns("dist", "__pycache__"))
    result = build_project(
        project,
        options={
            "dev": True,
            "source_maps": True,
            "minify": False,
            "bundle": False,
            "clean": True,
            "security_report": True,
        },
    )
    assert result["failed"] == 0, result["errors"]
    report = result["security_report"]
    assert report["strict"] is True
    assert report["diagnostics"]["errors"] == 0
    assert report["diagnostics"]["warnings"] == 0
    assert report["diagnostics"]["findings"] == []
    assert report["diagnostics"]["suppressed"] >= 1
    assert report["secrets"]["status"] == "clean"
    assert report["csp"]["status"] == "generated"
    assert report["integrity"]["status"] == "generated"
    assert report["csp"]["inline_hashes"]["script-src"]
    assert report["csp"]["inline_hashes"]["style-src"]

    out = project / "dist"
    assert (out / "security-report.json").is_file()
    assert (out / "_headers").is_file()
    assert (out / "security" / "csp.json").is_file()
    assert "Content-Security-Policy:" in (out / "_headers").read_text(encoding="utf-8")
    assert "static/secure.js" in report["integrity"]["assets"]


def _load_security_example(project: Path):
    spec = importlib.util.spec_from_file_location("teloce_security_example_app", project / "app.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_security_example_routes_enforce_csrf_redirects_and_headers(tmp_path: Path):
    pytest.importorskip("flask")
    project = tmp_path / "security"
    shutil.copytree(SECURITY_EXAMPLE, project, ignore=shutil.ignore_patterns("dist", "__pycache__"))
    module = _load_security_example(project)
    app = module.create_app(build=False)
    client = app.test_client()

    home = client.get("/")
    assert home.status_code == 200
    assert home.headers["X-Content-Type-Options"] == "nosniff"
    assert home.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    policy = home.headers["Content-Security-Policy"]
    assert "default-src 'self'" in policy
    assert "'sha256-" in policy
    html = home.get_data(as_text=True)
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert match, "template must expose the CSRF token"
    token = match.group(1)

    # The CSP script hash must match the inline module bootstrap served to the browser.
    script = re.search(r'<script type="module">(.*?)</script>', html, re.DOTALL)
    assert script, "template must contain the module bootstrap"
    digest = base64.b64encode(hashlib.sha256(script.group(1).encode("utf-8")).digest()).decode("ascii")
    assert f"'sha256-{digest}'" in policy

    notes = client.get("/api/notes").get_json()["notes"]
    assert notes and notes[0]["title"] == "Sanitized HTML preview"

    missing = client.post("/api/notes", json={"title": "Blocked", "body": "<p>x</p>"})
    assert missing.status_code == 403

    created = client.post(
        "/api/notes",
        json={"title": "Allowed", "body": "<p>ok</p>"},
        headers={"X-CSRFToken": token},
    )
    assert created.status_code == 201
    assert created.get_json()["title"] == "Allowed"

    external = client.get("/go?next=https://evil.example/phish")
    assert external.status_code == 302
    assert external.headers["Location"] == "/"
    protocol_relative = client.get("/go?next=//evil.example/phish")
    assert protocol_relative.headers["Location"] == "/"
    local = client.get("/go?next=/notes?tab=1")
    assert local.headers["Location"] == "/notes?tab=1"

    report = json.loads((project / "dist" / "security-report.json").read_text(encoding="utf-8"))
    assert report["diagnostics"]["findings"] == []


def test_security_example_renders_sanitized_html_and_safe_url_in_browser(tmp_path: Path):
    sync_api = pytest.importorskip("playwright.sync_api")
    pytest.importorskip("flask")
    from werkzeug.serving import make_server

    project = tmp_path / "security"
    shutil.copytree(SECURITY_EXAMPLE, project, ignore=shutil.ignore_patterns("dist", "__pycache__"))
    module = _load_security_example(project)
    app = module.create_app(build=False)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="networkidle")
            assert page.locator(".preview").inner_html() == "<p>Hello <strong>safe</strong> markup.</p>"
            assert (
                page.get_by_role("link", name="Open with safeUrl()").get_attribute("href")
                == "https://example.com/docs"
            )
            page.locator("textarea").first.fill("<p>Hi <b>there</b></p><script>alert(1)</script>")
            page.get_by_role("button", name="Sanitize preview").click()
            assert page.locator(".preview").inner_html() == "<p>Hi <b>there</b></p>"
            page.get_by_placeholder("https://example.com").fill("javascript:alert(1)")
            assert page.locator(".value").inner_text() == "(rejected)"
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
