"""Flask and Chromium checks for the packaged Teloce UI users example."""

import importlib.util
import os
import shutil
import threading
from pathlib import Path

import pytest

from teloce.build.builder import Builder

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "ui-users"


def build_users_app(project: Path):
    pytest.importorskip("flask")
    shutil.copytree(EXAMPLE, project)
    result = Builder({"dev": True, "source_maps": False}).build(project)
    assert result["failed"] == 0, result["errors"]
    assert result["compiled"] == 8, result
    spec = importlib.util.spec_from_file_location(
        f"teloce_ui_users_{project.name.replace('-', '_')}", project / "app.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = module.create_app()
    app.config.update(TESTING=True)
    return app


def test_ui_users_flask_crud_csrf_and_validation(tmp_path: Path):
    app = build_users_app(tmp_path / "ui-users")
    client = app.test_client()
    assert client.get("/").status_code == 302
    assert client.get("/users").status_code == 200
    assert client.get("/users/1").status_code == 200
    assert client.get("/users/999").status_code == 404

    users = client.get("/api/users").get_json()["rows"]
    assert [user["email"] for user in users] == ["ada@example.com", "grace@example.com"]
    rejected = client.post(
        "/api/users",
        data={"name": "New User", "email": "new@example.com", "role": "member"},
    )
    assert rejected.status_code == 403

    with client.session_transaction() as session:
        token = session["csrf_token"]
    headers = {"X-CSRFToken": token}
    invalid = client.post(
        "/api/users",
        data={"name": "", "email": "bad", "role": "unknown"},
        headers=headers,
    )
    assert invalid.status_code == 422
    assert set(invalid.get_json()["errors"]) == {"name", "email", "role"}

    created = client.post(
        "/api/users",
        data={"name": "New User", "email": "new@example.com", "role": "member"},
        headers=headers,
    )
    assert created.status_code == 201
    new_user = client.get("/api/users").get_json()["rows"][-1]
    updated = client.post(
        f"/api/users/{new_user['id']}",
        data={"name": "Updated User", "email": "new@example.com", "role": "admin"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert client.get("/api/users").get_json()["rows"][-1]["name"] == "Updated User"
    deleted = client.post(f"/api/users/{new_user['id']}/delete", headers=headers)
    assert deleted.status_code == 200
    assert len(client.get("/api/users").get_json()["rows"]) == 2


@pytest.mark.skipif(
    os.environ.get("TELOCE_BROWSER_TESTS") != "1",
    reason="Set TELOCE_BROWSER_TESTS=1 to run browser regressions",
)
def test_ui_users_crud_in_chromium(tmp_path: Path):
    sync_api = pytest.importorskip("playwright.sync_api")
    from werkzeug.serving import make_server

    app = build_users_app(tmp_path / "ui-users")
    server = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=["--no-sandbox"])
            try:
                page = browser.new_page(viewport={"width": 360, "height": 800})
                page_errors = []
                console_errors = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.on(
                    "console",
                    lambda message: (
                        console_errors.append(message.text)
                        if message.type == "error"
                        else None
                    ),
                )
                page.goto(f"http://127.0.0.1:{server.server_port}/users")
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), page.evaluate(
                    "[...document.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).map(e => [e.tagName, e.className, e.getBoundingClientRect().right, getComputedStyle(e).overflowX])"
                )
                page.get_by_role(
                    "row", name="Ada Lovelace ada@example.com admin"
                ).wait_for()
                search = page.get_by_role("searchbox")
                search.fill("Grace")
                assert page.get_by_role(
                    "row", name="Grace Hopper grace@example.com member"
                ).is_visible()
                search.fill("")

                page.get_by_role(
                    "row", name="Ada Lovelace ada@example.com admin"
                ).click()
                assert (
                    page.get_by_label("Name").input_value() == "Ada Lovelace"
                ), page.locator("uiinput").first.evaluate(
                    "(host) => [host.outerHTML, host.querySelector('input')?.value]"
                )
                assert page.get_by_label("Email").input_value() == "ada@example.com"
                assert page.get_by_label("Role").input_value() == "admin"
                page.get_by_label("Name").fill("Ada Byron")
                page.get_by_role("button", name="Save user").click()
                page.get_by_role(
                    "row", name="Ada Byron ada@example.com admin"
                ).wait_for()

                page.get_by_role("row", name="Ada Byron ada@example.com admin").click()
                page.get_by_role("button", name="Delete user").click()
                page.get_by_role(
                    "row", name="Grace Hopper grace@example.com member"
                ).wait_for()
                assert (
                    page.get_by_role(
                        "row", name="Ada Byron ada@example.com admin"
                    ).count()
                    == 0
                )

                page.get_by_role("button", name="Toggle navigation").click()
                page.get_by_role("link", name="Create user").click()
                page.get_by_label("Name").fill("Katherine Johnson")
                page.get_by_label("Email").fill("katherine@example.com")
                page.get_by_label("Role").select_option("admin")
                page.get_by_role("button", name="Save user").click()
                page.get_by_role(
                    "row", name="Katherine Johnson katherine@example.com admin"
                ).wait_for()
                assert page_errors == []
                assert console_errors == []
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join()
