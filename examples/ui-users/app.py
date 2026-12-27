"""Flask CRUD host for the packaged Teloce UI users example."""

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
        "TELOCE_UI_USERS_SECRET_KEY", "local-ui-users-example-secret"
    )
    users = [
        {"id": 1, "name": "Ada Lovelace", "email": "ada@example.com", "role": "admin"},
        {"id": 2, "name": "Grace Hopper", "email": "grace@example.com", "role": "member"},
    ]
    next_id = 3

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
        return redirect(url_for("list_users"))

    @app.get("/users")
    def list_users():
        return render_template("index.html", mode="list", user={})

    @app.get("/users/new")
    def create_user_page():
        return render_template(
            "index.html",
            mode="create",
            user={"id": "", "name": "", "email": "", "role": "member"},
        )

    @app.get("/users/<int:user_id>")
    def edit_user_page(user_id: int):
        user = next((item for item in users if item["id"] == user_id), None)
        if user is None:
            return "User not found", 404
        return render_template("index.html", mode="edit", user=user)

    @app.get("/api/users")
    def api_users():
        return jsonify(rows=users)

    def validate_user():
        values = {
            "name": request.form.get("name", "").strip(),
            "email": request.form.get("email", "").strip().lower(),
            "role": request.form.get("role", ""),
        }
        errors = {}
        if not values["name"]:
            errors["name"] = "Enter a name."
        if "@" not in values["email"]:
            errors["email"] = "Enter a valid email address."
        if values["role"] not in {"admin", "member"}:
            errors["role"] = "Choose a valid role."
        return values, errors

    @app.post("/api/users")
    def add_user():
        nonlocal next_id
        values, errors = validate_user()
        if errors:
            return jsonify(errors=errors), 422
        if any(item["email"] == values["email"] for item in users):
            return jsonify(errors={"email": "A user with this email already exists."}), 409
        user = {"id": next_id, **values}
        next_id += 1
        users.append(user)
        return jsonify(ok=True, next=url_for("list_users")), 201

    @app.post("/api/users/<int:user_id>")
    def update_user(user_id: int):
        user = next((item for item in users if item["id"] == user_id), None)
        if user is None:
            return jsonify(detail="User not found."), 404
        values, errors = validate_user()
        if errors:
            return jsonify(errors=errors), 422
        if any(item["id"] != user_id and item["email"] == values["email"] for item in users):
            return jsonify(errors={"email": "A user with this email already exists."}), 409
        user.update(values)
        return jsonify(ok=True, next=url_for("list_users"))

    @app.post("/api/users/<int:user_id>/delete")
    def delete_user(user_id: int):
        user = next((item for item in users if item["id"] == user_id), None)
        if user is None:
            return jsonify(detail="User not found."), 404
        users.remove(user)
        return jsonify(ok=True, next=url_for("list_users"))

    app.extensions["ui_users"] = users
    return app


app = create_app()


if __name__ == "__main__":
    from teloce.build import build_project

    result = build_project(ROOT, options={"dev": True, "source_maps": True})
    if result["failed"]:
        raise SystemExit("\n".join(str(item.get("error", item)) for item in result["errors"]))
    app.run(debug=True, port=5004)
