"""Dependency-free development server with SSE reload notifications."""

from __future__ import annotations

import base64
import hashlib
import json
import queue
import re
import threading
from collections.abc import Iterable
from importlib.resources import files as package_files
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

#: Idle seconds before the server sends a keepalive on an HMR connection (a ``ping`` frame, or an SSE comment).
KEEPALIVE_SECONDS = 15

#: Browser side of hot reload. Runs as a classic script at the end of ``<body>``.
#: Server messages: ``reload`` rebuilt fine; ``build-error`` the last rebuild failed (fetch the details);
#: ``ping`` keepalive. Anything else is treated as ``reload`` so older servers keep working.
DEV_CLIENT_SCRIPT = """(function(){
const overlay=()=>window.__teloceOverlay;
const syncErrors=()=>{if(!overlay()||typeof fetch!=="function")return;fetch("/__teloce_errors",{cache:"no-store"}).then(r=>r.json()).then(d=>overlay()&&overlay().setBuildErrors((d&&d.errors)||[])).catch(()=>{});};
window.__teloce_sync_errors=syncErrors;
const reload=()=>{if(overlay())overlay().clear();if(window.__teloce_hmr_reload) window.__teloce_hmr_reload().catch(()=>location.reload()); else location.reload();};
const handle=kind=>{if(kind==="ping")return;if(kind==="build-error"){syncErrors();return;}reload();};
const listen=()=>{const s=new EventSource("/__teloce_hmr");s.addEventListener("reload",reload);s.addEventListener("build-error",()=>handle("build-error"));};
if(window.WebSocket){const ws=new WebSocket((location.protocol==="https:"?"wss://":"ws://")+location.host+"/__teloce_hmr");ws.onmessage=event=>handle(String(event.data));ws.onerror=listen;}else{listen();}
})();"""

#: Runs first in ``<head>`` so the overlay is listening before the application mounts and can show first-render errors.
OVERLAY_BOOTSTRAP = """import { installErrorOverlay } from "/__teloce_overlay.js";
window.__teloceOverlay = installErrorOverlay();
if (window.__teloce_sync_errors) window.__teloce_sync_errors();"""

_HEAD_OPEN = re.compile(r"<head(?:\s[^>]*)?>", re.IGNORECASE)
_ERROR_SHELL = (
    '<!doctype html><html><head><meta charset="utf-8"><title>Teloce build error</title></head>'
    "<body></body></html>"
)


def _inject_dev_client(html: str) -> str:
    """Add the overlay (first in ``<head>``) and the hot-reload client (end of ``<body>``) to a page."""
    overlay = f'<script type="module">{OVERLAY_BOOTSTRAP}</script>'
    client = f"<script>{DEV_CLIENT_SCRIPT}</script>"
    head = _HEAD_OPEN.search(html)
    if head:
        html = html[: head.end()] + overlay + html[head.end():]
    else:
        client = overlay + client
    return html.replace("</body>", client + "</body>", 1)


class _Handler(SimpleHTTPRequestHandler):
    server_version = "TeloceDev/1.0"

    def __init__(self, request, client_address, server):
        super().__init__(request, client_address, server, directory=server.directory)

    def do_GET(self):
        request_url = urlsplit(self.path)
        request_path = request_url.path
        request_query = request_url.query
        if request_path == "/__teloce_hmr":
            if self.headers.get("Upgrade", "").lower() == "websocket":
                self._serve_websocket()
                return
            self._serve_events()
            return
        if request_path == "/__teloce_errors":
            self._serve_json({"errors": self.server.current_build_errors()})
            return
        if request_path == "/__teloce_overlay.js" and self.server.hmr:
            self._serve_overlay_module()
            return
        # Browsers probe this automatically during dump/smoke tests. Return a
        # deliberate empty response instead of routing a missing asset through
        # the file handler, which can leave headless Chromium waiting on a
        # second error request while the page is otherwise quiescent.
        if request_path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        if request_path == "/":
            self.path = "/index.html"
        if urlsplit(self.path).path.endswith(".html"):
            candidate = Path(self.server.directory) / urlsplit(self.path).path.lstrip("/")
            # A failed build can leave no page to serve; show the errors on an empty page rather than a 404.
            has_page = candidate.is_file()
            if has_page or (self.server.hmr and self.server.current_build_errors()):
                body = candidate.read_text(encoding="utf-8") if has_page else _ERROR_SHELL
                if 'no_hmr=1' not in request_query and self.server.hmr:
                    body = _inject_dev_client(body)
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        candidate = Path(self.server.directory) / urlsplit(self.path).path.lstrip("/")
        if not candidate.is_file() and self.server.proxy_target:
            self._proxy("GET")
            return
        super().do_GET()

    def do_POST(self):
        if self.server.proxy_target:
            self._proxy("POST")
            return
        self.send_error(404)

    def _proxy(self, method: str):
        target = self.server.proxy_target.rstrip("/") + self.path  # type: ignore[attr-defined]
        body = None
        if method == "POST":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
        request = Request(target, data=body, method=method)
        for name, value in self.headers.items():
            if name.lower() not in {"host", "content-length"}:
                request.add_header(name, value)
        try:
            with urlopen(request, timeout=30) as response:
                payload = response.read()
                self.send_response(response.status)
                for name, value in response.headers.items():
                    if name.lower() not in {"connection", "transfer-encoding"}:
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        except HTTPError as error:
            self.send_response(error.code)
            self.end_headers()
            self.wfile.write(error.read())
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except URLError as error:
            self.send_error(502, f"Backend proxy failed: {error.reason}")

    def _serve_json(self, payload: Any):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_overlay_module(self):
        try:
            data = package_files("teloce.runtime").joinpath("overlay.js").read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        self.wfile.write(b": connected\n\n")
        self.wfile.flush()
        subscriber = queue.Queue()
        self.server.subscribe(subscriber)
        try:
            while True:
                try:
                    event = subscriber.get(timeout=KEEPALIVE_SECONDS)
                    payload = f"event: {event}\ndata: {{}}\n\n".encode()
                except queue.Empty:
                    payload = b": keepalive\n\n"
                self.wfile.write(payload)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        finally:
            self.server.unsubscribe(subscriber)

    def _serve_websocket(self):
        """Serve a minimal text WebSocket transport for browser HMR."""
        key = self.headers.get("Sec-WebSocket-Key")
        if not key:
            self.send_error(400, "Missing Sec-WebSocket-Key")
            return
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        subscriber = queue.Queue()
        self.server.subscribe(subscriber)
        try:
            while True:
                try:
                    event = subscriber.get(timeout=KEEPALIVE_SECONDS)
                except queue.Empty:
                    event = "ping"
                payload = event.encode("utf-8")
                if len(payload) < 126:
                    self.connection.sendall(bytes([0x81, len(payload)]) + payload)
                else:
                    self.connection.sendall(bytes([0x81, 126]) + len(payload).to_bytes(2, "big") + payload)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return
        finally:
            self.server.unsubscribe(subscriber)

    def log_message(self, format, *args):
        if getattr(self.server, "logging", True):
            super().log_message(format, *args)


class TeloceDevServer(ThreadingHTTPServer):
    """Serve the built application and broadcast rebuild events over SSE."""

    allow_reuse_address = True

    def __init__(self, host: str, port: int, directory: Path, logging: bool = True, proxy_target: str | None = None, hmr: bool = True):
        handler = type("TeloceRequestHandler", (_Handler,), {})
        handler.directory = str(directory)  # type: ignore[attr-defined]  # dynamic handler
        super().__init__((host, port), handler)
        self.directory = str(directory.resolve())
        self.proxy_target = proxy_target
        self.hmr = hmr
        self.subscribers: list[queue.Queue[str]] = []
        self._subscribers_lock = threading.Lock()
        self._build_errors: list[dict[str, Any]] = []
        self.logging = logging

    def subscribe(self, subscriber: queue.Queue[str]):
        with self._subscribers_lock:
            self.subscribers.append(subscriber)

    def unsubscribe(self, subscriber: queue.Queue[str]):
        with self._subscribers_lock:
            if subscriber in self.subscribers:
                self.subscribers.remove(subscriber)

    def _broadcast(self, event: str):
        with self._subscribers_lock:
            for subscriber in list(self.subscribers):
                subscriber.put(event)

    def current_build_errors(self) -> list[dict[str, Any]]:
        """Errors of the latest failed build, empty while the last build succeeded."""
        with self._subscribers_lock:
            return list(self._build_errors)

    def set_build_errors(self, errors: Iterable[dict[str, Any]]):
        """Record build errors without notifying browsers (used before any page is open)."""
        with self._subscribers_lock:
            self._build_errors = list(errors)

    def notify_build_error(self, errors: Iterable[dict[str, Any]]):
        """Remember a failed build and tell open pages to show it. No reload happens, so page state survives."""
        self.set_build_errors(errors)
        self._broadcast("build-error")

    def notify_reload(self):
        """A build succeeded: forget old errors and tell open pages to reload."""
        self.set_build_errors([])
        self._broadcast("reload")


def start_dev_server(host: str, port: int, directory: Path, proxy_target: str | None = None, hmr: bool = True) -> TeloceDevServer:
    server = TeloceDevServer(host, port, directory, proxy_target=proxy_target, hmr=hmr)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
