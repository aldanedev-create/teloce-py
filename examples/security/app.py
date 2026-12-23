"""Flask host for the security-hardening example.

The browser component imports ``teloce/secure`` helpers, the server uses
``teloce.security`` for CSRF and redirect validation, and the build runs with
strict security diagnostics plus ``--security-report`` artifacts.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, request, session

from teloce.build import build_project
from teloce.security import (
    SAFE_METHODS,
    csrf_token,
    load_security_config,
    safe_next_url,
    security_headers,
    validate_csrf,
)

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"

NOTES = [
    {
        "id": 1,
        "title": "Sanitized HTML preview",
        "html": (
            "<p>Hello <strong>safe</strong> markup.</p>"
            "<script>alert('blocked by sanitize')</script>"
            "<img src=\"/static/favicon.svg\" onerror=\"alert('blocked too')\" alt=\"\">"
        ),
    }
]


def build_assets() -> dict[str, object]:
    """Build the component and write the security report artifacts."""

    result: dict[str, object] = build_project(
        ROOT,
        DIST,
        options={
            "dev": True,
            "source_maps": True,
            "minify": False,
            "bundle": False,
            "clean": True,
            "security_report": True,
        },
    )
    return result


def _load_csp_policy() -> str | None:
    """Read the generated CSP from the build report so inline hashes match."""

    path = DIST / "security" / "csp.json"
    if not path.is_file():
        return None
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    policy = artifact.get("policy")
    return str(policy) if policy else None


def create_app(*, build: bool = True) -> Flask:
    if build:
        build_assets()

    app = Flask(__name__, static_folder=str(DIST / "static"), template_folder=str(ROOT / "templates"))
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("TELOCE_SECURITY_SECRET_KEY", "local-development-secret"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("TELOCE_SECURITY_COOKIE_SECURE") == "1",
    )

    config = load_security_config(ROOT)
    headers = security_headers(config, csp=_load_csp_policy())

    @app.before_request
    def ensure_csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = csrf_token()

    @app.before_request
    def protect_mutations():
        if request.method in SAFE_METHODS:
            return None
        if validate_csrf(
            request.method,
            expected=session.get("csrf_token"),
            headers=request.headers,
            form=request.form,
            cookies=request.cookies,
        ):
            return None
        if request.path.startswith("/api/"):
            return jsonify({"error": "CSRF validation failed."}), 403
        abort(403)

    @app.context_processor
    def inject_csrf_token():
        return {"csrf_token": session.get("csrf_token", "")}

    @app.after_request
    def add_security_headers(response):
        for name, value in headers.items():
            response.headers.setdefault(name, value)
        return response

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.get("/api/notes")
    def list_notes():
        return jsonify({"notes": NOTES})

    @app.post("/api/notes")
    def create_note():
        payload = request.get_json(silent=True) or {}
        title = " ".join(str(payload.get("title", "")).split())
        body = str(payload.get("body", "")).strip()
        if not title or len(title) > 120:
            return jsonify({"error": "Title must contain 1-120 characters."}), 400
        if len(body) > 2000:
            return jsonify({"error": "Body must be 2,000 characters or fewer."}), 400
        note = {"id": NOTES[-1]["id"] + 1 if NOTES else 1, "title": title, "html": body}
        NOTES.append(note)
        return jsonify(note), 201

    @app.get("/go")
    def safe_redirect():
        target = safe_next_url(
            request.args.get("next"),
            default="/",
            base_url=request.host_url,
        )
        return redirect(target)

    return app


app = create_app()


if __name__ == "__main__":
    print("Serving http://127.0.0.1:5058/")
    app.run(host="127.0.0.1", port=5058, debug=True, use_reloader=False)
