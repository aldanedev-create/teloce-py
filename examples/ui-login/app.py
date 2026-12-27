"""Flask host for the packaged Teloce UI sign-in example."""

from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from teloce.security import SAFE_METHODS, csrf_token, validate_csrf

ROOT = Path(__file__).resolve().parent


def create_app() -> Flask:
    app = Flask(
        __name__,
        static_folder=str(ROOT / "dist" / "static"),
        template_folder=str(ROOT / "templates"),
    )
    app.config["SECRET_KEY"] = os.environ.get(
        "TELOCE_UI_LOGIN_SECRET_KEY", "local-ui-login-example-secret"
    )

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
        return jsonify({"detail": "CSRF validation failed."}), 403

    @app.context_processor
    def inject_csrf_token():
        return {"csrf_token": session.get("csrf_token", "")}

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.post("/login")
    def login():
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if email != "demo@example.com":
            return jsonify({"errors": {"email": "No account uses this email."}}), 400
        if password != "teloce-demo":
            return jsonify({"errors": {"password": "The password is incorrect."}}), 401
        session["user"] = email
        return jsonify({"ok": True, "next": url_for("dashboard")})

    @app.get("/dashboard")
    def dashboard():
        if "user" not in session:
            return redirect(url_for("home"))
        return render_template("dashboard.html", email=session["user"])

    return app


app = create_app()


if __name__ == "__main__":
    from teloce.build import build_project

    result = build_project(ROOT, options={"dev": True, "source_maps": True})
    if result["failed"]:
        raise SystemExit("\n".join(str(item.get("error", item)) for item in result["errors"]))
    app.run(debug=True, port=5003)
