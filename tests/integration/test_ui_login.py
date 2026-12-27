"""Flask and Chromium checks for the packaged Teloce UI sign-in example."""

import importlib.util
import os
import shutil
import threading
from pathlib import Path

import pytest

from teloce.build.builder import Builder

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "ui-login"


def build_example(project: Path, build_options: dict) -> tuple[object, object]:
    pytest.importorskip("flask")
    shutil.copytree(EXAMPLE, project)
    result = Builder({"source_maps": False, **build_options}).build(project)
    assert result["failed"] == 0, result["errors"]
    assert result["compiled"] == 5, result
    spec = importlib.util.spec_from_file_location(
        f"teloce_ui_login_{project.name.replace('-', '_')}", project / "app.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = module.create_app()
    app.config.update(TESTING=True)
    return app, result


@pytest.mark.parametrize(
    "build_options",
    [{"dev": True}, {"mode": "production"}],
    ids=["dev", "production"],
)
def test_ui_login_flask_csrf_and_authentication(tmp_path: Path, build_options):
    app, _ = build_example(tmp_path / "ui-login", build_options)
    client = app.test_client()

    page = client.get("/")
    assert page.status_code == 200
    assert client.get("/static/js/App.js").status_code == 200
    with client.session_transaction() as session:
        token = session["csrf_token"]

    rejected = client.post(
        "/login",
        data={"email": "demo@example.com", "password": "teloce-demo"},
    )
    assert rejected.status_code == 403

    invalid = client.post(
        "/login",
        data={"email": "demo@example.com", "password": "wrong"},
        headers={"X-CSRFToken": token},
    )
    assert invalid.status_code == 401
    assert invalid.get_json()["errors"]["password"]

    accepted = client.post(
        "/login",
        data={"email": "demo@example.com", "password": "teloce-demo"},
        headers={"X-CSRFToken": token},
    )
    assert accepted.status_code == 200
    assert accepted.get_json()["ok"] is True
    assert b"Dashboard" in client.get("/dashboard").data


@pytest.mark.skipif(
    os.environ.get("TELOCE_BROWSER_TESTS") != "1",
    reason="Set TELOCE_BROWSER_TESTS=1 to run browser regressions",
)
@pytest.mark.parametrize(
    "build_options",
    [{"dev": True}, {"mode": "production"}],
    ids=["dev", "production"],
)
def test_ui_login_in_chromium_with_keyboard(tmp_path: Path, build_options):
    sync_api = pytest.importorskip("playwright.sync_api")
    from werkzeug.serving import make_server

    app, _ = build_example(tmp_path / "ui-login", build_options)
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
                login_statuses = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.on(
                    "response",
                    lambda response: (
                        login_statuses.append(response.status)
                        if response.url.endswith("/login")
                        else None
                    ),
                )
                page.on(
                    "console",
                    lambda message: (
                        console_errors.append(message.text)
                        if message.type == "error"
                        and "status of 401 (UNAUTHORIZED)" not in message.text
                        else None
                    ),
                )
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.get_by_role("heading", name="Sign in").wait_for()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )

                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement.name") == "email"
                page.keyboard.type("demo@example.com")
                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement.name") == "password"
                page.keyboard.type("wrong")
                page.keyboard.press("Tab")
                page.get_by_role("button", name="Sign in").wait_for(state="visible")
                page.keyboard.press("Enter")
                page.locator("[data-ui-server-error]").wait_for()
                assert (
                    "incorrect"
                    in page.locator("[data-ui-server-error]").inner_text().lower()
                )
                assert page.evaluate("document.activeElement.name") == "password"

                page.keyboard.press("Control+A")
                page.keyboard.type("teloce-demo")
                page.keyboard.press("Tab")
                page.keyboard.press("Enter")
                page.get_by_role("heading", name="Dashboard").wait_for()
                assert page_errors == []
                assert console_errors == []
                assert login_statuses == [401, 200]
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join()
