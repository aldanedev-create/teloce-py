"""The development error overlay: build-error normalisation, the dev server routes and the real CLI."""

from __future__ import annotations

import base64
import http.client
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from teloce.build.builder import Builder
from teloce.cli import server as server_module
from teloce.cli.server import start_dev_server
from teloce.debug.overlay import MAX_ERRORS, format_build_errors, normalize_build_errors

# --------------------------------------------------------------------------- normalizer


def _compiler_error(root: Path, *diagnostics: dict, file: str = "a.vel") -> dict:
    """Shape produced by Builder: ``str(Exception(list_of_dicts))`` in ``error``."""
    return {"file": str(root / file), "error": str(list(diagnostics)), "diagnostic": None}


def test_normalizer_recovers_structure_from_the_builders_flattened_error(tmp_path):
    entry = _compiler_error(tmp_path, {
        "message": "Missing <template> section", "code": "E1001", "filename": str(tmp_path / "a.vel"),
        "line": 2, "column": 23, "suggestions": ["Add a template block"],
    })
    assert normalize_build_errors([entry], tmp_path) == [{
        "file": "a.vel", "message": "Missing <template> section", "code": "E1001",
        "suggestions": ["Add a template block"], "notes": [],
    }]


def test_normalizer_never_reports_a_position(tmp_path):
    # The compiler's line is relative to the failing block, so it must not leak out as a file position.
    record = normalize_build_errors([_compiler_error(tmp_path, {"message": "m", "line": 2, "column": 5})], tmp_path)[0]
    assert not {"line", "column", "frame"} & set(record)


def test_normalizer_falls_back_to_the_plain_text(tmp_path):
    record = normalize_build_errors([{"file": "x.vel", "error": "boom"}], tmp_path)[0]
    assert record["message"] == "boom" and record["file"] == "x.vel" and record["code"] is None


def test_normalizer_never_executes_the_error_text(tmp_path):
    marker = tmp_path / "pwned"
    payload = f"[__import__('pathlib').Path({str(marker)!r}).touch()]"
    record = normalize_build_errors([{"file": "x.vel", "error": payload}], tmp_path)[0]
    assert not marker.exists()
    assert record["message"] == payload


def test_normalizer_uses_a_structured_diagnostic_when_present(tmp_path):
    entry = {"file": "x.vel", "error": "ignored", "diagnostic": {"message": "structured", "code": "E2000"}}
    record = normalize_build_errors([entry], tmp_path)[0]
    assert (record["message"], record["code"]) == ("structured", "E2000")


def test_normalizer_makes_project_paths_relative_and_keeps_outside_paths(tmp_path):
    inside = normalize_build_errors([_compiler_error(tmp_path, {"message": "m"}, file="static/js/A.vel")], tmp_path)[0]
    assert inside["file"] == "static/js/A.vel"
    outside = normalize_build_errors([{"file": "/elsewhere/B.vel", "error": "m"}], tmp_path)[0]
    assert outside["file"] == "/elsewhere/B.vel"


def test_normalizer_drops_exact_duplicates(tmp_path):
    entry = _compiler_error(tmp_path, {"message": "same", "code": "E1"}, {"message": "same", "code": "E1"}, {"message": "other"})
    assert [r["message"] for r in normalize_build_errors([entry], tmp_path)] == ["same", "other"]


def test_normalizer_caps_the_list_and_says_how_many_were_hidden(tmp_path):
    entries = [{"file": f"{n}.vel", "error": f"error {n}"} for n in range(MAX_ERRORS + 10)]
    records = normalize_build_errors(entries, tmp_path)
    assert len(records) == MAX_ERRORS
    assert "11 more errors" in records[-1]["message"]


def test_normalizer_truncates_a_huge_message(tmp_path):
    record = normalize_build_errors([{"file": "x", "error": "z" * 100_000}], tmp_path)[0]
    assert len(record["message"]) < 5000 and record["message"].endswith("(truncated)")


def test_normalizer_output_is_json_serialisable(tmp_path):
    json.dumps(normalize_build_errors([_compiler_error(tmp_path, {"message": "m", "suggestions": ["s"], "notes": ["n"]}), "bare", None], tmp_path))


def test_normalizer_accepts_an_empty_list():
    assert normalize_build_errors([]) == []


def test_terminal_format_lists_file_code_message_and_fix(tmp_path):
    text = format_build_errors(normalize_build_errors([_compiler_error(tmp_path, {"message": "bad", "code": "E1001", "suggestions": ["do x"]})], tmp_path))
    assert "✖ a.vel [E1001]" in text and "  bad" in text and "  Fix: do x" in text


def test_normalizer_understands_what_the_real_builder_reports(tmp_path):
    """Pins the contract this module depends on: compiler failures reach us as a list repr."""
    (tmp_path / "static/js").mkdir(parents=True)
    (tmp_path / "static/js/App.vel").write_text("<template>\n  <div>\n    <p>unclosed\n  </div>\n</template>\n")
    builder = Builder({"dev": True, "source_maps": False, "incremental": False, "clean": True, "static_dir": "static"})
    try:
        result = builder.build(tmp_path, tmp_path / "dist")
    finally:
        builder.close()
    assert result["errors"], "the broken component must fail the build"
    records = normalize_build_errors(result["errors"], tmp_path)
    assert records and all(r["file"] == "static/js/App.vel" and r["code"] == "E1001" for r in records)
    assert any("Missing closing tag" in r["message"] for r in records)
    assert not any(r["message"].lstrip().startswith("[{") for r in records), "the repr must have been parsed, not shown"


# --------------------------------------------------------------------------- server


@pytest.fixture
def dist(tmp_path):
    (tmp_path / "index.html").write_text('<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/app.js"></script></body></html>')
    return tmp_path


@pytest.fixture
def make_server():
    servers = []

    def make(directory, **kwargs):
        server = start_dev_server("127.0.0.1", 0, directory, **kwargs)
        servers.append(server)
        return server

    yield make
    for server in servers:
        server.shutdown()
        server.server_close()


def _get(server, path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}", timeout=5) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read().decode("utf-8")


ERRORS = [{"file": "a.vel", "message": "bad", "code": "E1001", "suggestions": [], "notes": []}]


def test_errors_endpoint_follows_the_build_lifecycle(dist, make_server):
    server = make_server(dist)
    status, headers, body = _get(server, "/__teloce_errors")
    assert (status, json.loads(body)) == (200, {"errors": []})
    assert headers["Cache-Control"] == "no-store" and headers["Content-Type"].startswith("application/json")

    server.notify_build_error(ERRORS)
    assert json.loads(_get(server, "/__teloce_errors")[2]) == {"errors": ERRORS}

    server.notify_reload()
    assert json.loads(_get(server, "/__teloce_errors")[2]) == {"errors": []}


def test_overlay_module_is_served_from_the_package(dist, make_server):
    status, headers, body = _get(make_server(dist), "/__teloce_overlay.js")
    assert status == 200 and headers["Content-Type"].startswith("text/javascript")
    assert "export function installErrorOverlay" in body


def test_overlay_module_is_not_served_when_hmr_is_off(dist, make_server):
    assert _get(make_server(dist, hmr=False), "/__teloce_overlay.js")[0] == 404


def test_overlay_loads_before_the_app_and_the_reload_client_loads_last(dist, make_server):
    html = _get(make_server(dist), "/")[2]
    assert html.index('<script type="module">import { installErrorOverlay }') < html.index('src="/app.js"')
    assert html.index("<head>") < html.index("installErrorOverlay") and html.index("/__teloce_hmr") > html.index('src="/app.js"')


def test_no_hmr_query_leaves_the_page_untouched(dist, make_server):
    html = _get(make_server(dist), "/?no_hmr=1")[2]
    assert "installErrorOverlay" not in html and "/__teloce_hmr" not in html


def test_page_without_a_head_still_gets_the_overlay(tmp_path, make_server):
    (tmp_path / "index.html").write_text("<body><header>top</header><main>x</main></body>")
    html = _get(make_server(tmp_path), "/")[2]
    assert "installErrorOverlay" in html and "<header>top</header>" in html, "<header> must not be mistaken for <head>"


def test_a_build_with_no_page_shows_the_errors_instead_of_a_404(tmp_path, make_server):
    server = make_server(tmp_path)
    assert _get(server, "/")[0] == 404
    server.set_build_errors(ERRORS)
    status, _, html = _get(server, "/")
    assert status == 200 and "Teloce build error" in html and "installErrorOverlay" in html


def test_the_error_page_is_not_served_when_hmr_is_off(tmp_path, make_server):
    server = make_server(tmp_path, hmr=False)
    server.set_build_errors(ERRORS)
    assert _get(server, "/")[0] == 404


def test_overlay_works_with_a_proxied_backend(dist, make_server):
    """`teloce dev --proxy`: built pages get the overlay, everything else still reaches the backend."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Backend(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"from": "backend"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    backend = HTTPServer(("127.0.0.1", 0), Backend)
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    try:
        server = make_server(dist, proxy_target=f"http://127.0.0.1:{backend.server_port}")
        server.set_build_errors(ERRORS)
        assert "installErrorOverlay" in _get(server, "/")[2]
        assert json.loads(_get(server, "/api/items")[2]) == {"from": "backend"}
        assert json.loads(_get(server, "/__teloce_errors")[2]) == {"errors": ERRORS}, "the dev routes must not be proxied"
        assert "installErrorOverlay" in _get(server, "/__teloce_overlay.js")[2]
    finally:
        backend.shutdown()
        backend.server_close()


def _upgrade(server):
    sock = socket.create_connection(("127.0.0.1", server.server_port), timeout=5)
    key = base64.b64encode(b"teloce-test-key!").decode()
    sock.sendall((f"GET /__teloce_hmr HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        buffer += sock.recv(1024)
    assert b"101" in buffer.split(b"\r\n", 1)[0]
    return sock, buffer.split(b"\r\n\r\n", 1)[1]


def _frame(sock, pending=b""):
    data = pending
    while len(data) < 2:
        data += sock.recv(1024)
    length = data[1] & 0x7F
    while len(data) < 2 + length:
        data += sock.recv(1024)
    return data[2:2 + length].decode()


def test_websocket_clients_are_told_about_build_errors_and_reloads(dist, make_server):
    server = make_server(dist)
    sock, pending = _upgrade(server)
    try:
        for _ in range(100):
            if server.subscribers:
                break
            time.sleep(0.02)
        server.notify_build_error(ERRORS)
        assert _frame(sock, pending) == "build-error"
        server.notify_reload()
        assert _frame(sock) == "reload"
    finally:
        sock.close()


def test_keepalive_is_a_ping_and_never_a_reload(dist, make_server, monkeypatch):
    monkeypatch.setattr(server_module, "KEEPALIVE_SECONDS", 0.1)
    sock, pending = _upgrade(make_server(dist))
    try:
        assert _frame(sock, pending) == "ping"
    finally:
        sock.close()


def test_event_stream_clients_receive_build_errors(dist, make_server):
    server = make_server(dist)
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.request("GET", "/__teloce_hmr", headers={"Accept": "text/event-stream"})
    response = connection.getresponse()
    try:
        assert response.status == 200
        for _ in range(100):
            if server.subscribers:
                break
            time.sleep(0.02)
        server.notify_build_error(ERRORS)
        lines = []
        while len(lines) < 4:
            line = response.fp.readline().decode().strip()
            if line:
                lines.append(line)
            if "event: build-error" in lines:
                break
        assert "event: build-error" in lines
    finally:
        connection.close()


# --------------------------------------------------------------------------- the real CLI


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_dev_keeps_serving_and_reports_a_project_that_is_broken_at_startup(tmp_path):
    (tmp_path / "static/js").mkdir(parents=True)
    (tmp_path / "templates").mkdir()
    (tmp_path / "static/js/App.vel").write_text("<template><div>unclosed</template>\n")
    (tmp_path / "templates/index.html").write_text('<!doctype html><html><head></head><body><div id="app"></div></body></html>')
    port = _free_port()
    process = subprocess.Popen([sys.executable, "-m", "teloce", "dev", "--port", str(port)], cwd=tmp_path,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        errors = []
        deadline = time.time() + 30
        while time.time() < deadline and not errors:
            assert process.poll() is None, f"teloce dev exited early:\n{process.stdout.read()}"
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/__teloce_errors", timeout=2) as response:
                    errors = json.loads(response.read())["errors"]
            except OSError:
                time.sleep(0.2)
        assert errors, "the dev server should report the build errors"
        assert errors[0]["code"] == "E1001" and errors[0]["file"] == "static/js/App.vel"
        assert process.poll() is None, "the dev server must keep running"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            assert "installErrorOverlay" in response.read().decode()
    finally:
        process.terminate()
        output = process.communicate(timeout=10)[0]
    assert "Initial build failed" in output and "✖ static/js/App.vel [E1001]" in output
