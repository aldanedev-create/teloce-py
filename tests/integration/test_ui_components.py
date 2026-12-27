"""Browser coverage for the packaged Teloce UI components."""

import functools
import http.server
import json
import os
import threading
from pathlib import Path

import pytest

from teloce.build.builder import Builder

APP_SOURCE = """
<template>
  <main>
    <UiInput v-model="name" name="name" label="Name" />
    <output id="name-value">{{ name }}</output>
    <UiTextarea v-model="notes" name="notes" label="Notes" />
    <output id="notes-value">{{ notes }}</output>
    <UiSelect v-model="choice" name="choice" label="Choice" :options="options" />
    <output id="choice-value">{{ choice }}</output>
    <UiCheckbox v-model="checked" name="checked" label="Accepted" />
    <output id="checked-value">{{ checked }}</output>
    <UiAlert type="error" dismissible>Dismiss this alert</UiAlert>
    <UiButton busy>Saving</UiButton>
    <UiForm action="/validate">
      <UiInput name="email" label="Email" type="email" />
      <UiButton type="submit">Validate email</UiButton>
    </UiForm>
    <UiTable :rows="rows" :columns="columns" searchable :page-size="1">
      <span slot="empty" data-testid="empty-slot">No matching rows.</span>
    </UiTable>
    <button id="modal-trigger" type="button" @click="modalOpen = true">Open dialog</button>
    <UiModal :open="modalOpen" title="Test dialog" @close="modalOpen = false">
      <input id="modal-first" aria-label="First dialog field" />
      <button id="modal-last" type="button">Last dialog control</button>
    </UiModal>
    <UiNavbar brand="Example" :links="links" />
  </main>
</template>
<script>
import { UiAlert, UiButton, UiCheckbox, UiForm, UiInput, UiModal, UiNavbar, UiSelect, UiTable, UiTextarea } from "teloce/ui";
export default {
  components: { UiAlert, UiButton, UiCheckbox, UiForm, UiInput, UiModal, UiNavbar, UiSelect, UiTable, UiTextarea },
  data() {
    return {
      name: "Initial",
      notes: "Note",
      choice: "a",
      checked: false,
      modalOpen: false,
      options: [{ value: "a", label: "Alpha" }, { value: "b", label: "Beta" }],
      rows: [{ id: 1, name: "<img src=x onerror=alert(1)>" }, { id: 2, name: "Row Two" }],
      columns: [{ key: "name", label: "Name" }],
      links: [{ href: "/home", label: "Home" }],
    };
  },
};
</script>
"""


def build_ui_app(project: Path, build_options: dict) -> Path:
    source = project / "static" / "js" / "App.vel"
    source.parent.mkdir(parents=True)
    source.write_text(APP_SOURCE, encoding="utf-8")
    result = Builder({"source_maps": False, **build_options}).build(project)
    assert result["failed"] == 0, result["errors"]
    assert result["compiled"] == 11, result
    dist = project / "dist"
    stylesheets = "".join(
        f'<link rel="stylesheet" href="/{stylesheet.name}">'
        for stylesheet in dist.glob("styles*.css")
    )
    (dist / "index.html").write_text(
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'{stylesheets}<main id="app"></main><script type="module">'
        'import { mount } from "/static/js/App.js"; mount("#app");'
        "</script>",
        encoding="utf-8",
    )
    return dist


@pytest.mark.skipif(
    os.environ.get("TELOCE_BROWSER_TESTS") != "1",
    reason="Set TELOCE_BROWSER_TESTS=1 to run browser regressions",
)
@pytest.mark.parametrize(
    "build_options",
    [{"dev": True}, {"mode": "production"}],
    ids=["dev", "production"],
)
def test_ui_components_in_chromium(tmp_path: Path, build_options):
    sync_api = pytest.importorskip("playwright.sync_api")
    dist = build_ui_app(tmp_path / "ui-components", build_options)
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(dist)
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=["--no-sandbox"])
            try:
                page = browser.new_page(viewport={"width": 360, "height": 800})
                page_errors = []
                console_errors = []
                validation_statuses = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.on(
                    "response",
                    lambda response: (
                        validation_statuses.append(response.status)
                        if response.url.endswith("/validate")
                        else None
                    ),
                )
                page.on(
                    "console",
                    lambda message: (
                        console_errors.append(message.text)
                        if message.type == "error"
                        and "status of 422 (Unprocessable Entity)" not in message.text
                        else None
                    ),
                )
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.get_by_label("Name").wait_for()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), page.evaluate(
                    "[...document.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).map(e => [e.tagName, e.className, e.getBoundingClientRect().right, getComputedStyle(e).overflowX])"
                )
                light_bg = page.evaluate(
                    "getComputedStyle(document.documentElement).getPropertyValue('--ui-bg').trim()"
                )
                assert light_bg == "#f8fafc"

                assert page.get_by_label("Name").input_value() == "Initial"
                assert page.get_by_label("Notes").input_value() == "Note"
                assert page.get_by_label("Choice").input_value() == "a"
                page.get_by_label("Name").fill("Updated")
                assert page.locator("#name-value").inner_text() == "Updated"
                page.get_by_label("Notes").fill("Edited note")
                assert page.locator("#notes-value").inner_text() == "Edited note"
                page.get_by_label("Choice").select_option("b")
                assert page.locator("#choice-value").inner_text() == "b"
                page.get_by_label("Accepted").check()
                assert page.locator("#checked-value").inner_text() == "true"
                assert page.get_by_text("Dismiss this alert").is_visible()
                page.get_by_role("button", name="Dismiss alert").click()
                assert page.get_by_text("Dismiss this alert").count() == 0
                assert page.get_by_role("button", name="Saving").is_disabled()

                page.route(
                    "**/validate",
                    lambda route: route.fulfill(
                        status=422,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "detail": [
                                    {"loc": ["body", "email"], "msg": "Invalid email"}
                                ]
                            }
                        ),
                    ),
                )
                page.get_by_label("Email").fill("person@example.com")
                page.get_by_role("button", name="Validate email").click()
                assert (
                    page.locator("[data-ui-server-error]").inner_text()
                    == "Invalid email"
                )
                assert (
                    page.get_by_label("Email").get_attribute("aria-invalid") == "true"
                )
                assert page.evaluate("document.activeElement.name") == "email"

                assert page.locator(".ui-table img").count() == 0
                assert "&lt;img" in page.locator(".ui-table").inner_html()
                assert "<img" in page.locator(".ui-table").inner_text()
                page.get_by_role("button", name="Next").click()
                assert "Row Two" in page.locator(".ui-table").inner_text()
                page.get_by_role("searchbox").fill("missing")
                assert page.get_by_test_id("empty-slot").is_visible()
                assert "No rows found" not in page.locator(".ui-table").inner_text()
                page.get_by_role("searchbox").fill("")

                page.get_by_role("button", name="Open dialog").click()
                assert page.get_by_role("dialog", name="Test dialog").is_visible()
                assert (
                    page.evaluate("document.activeElement.getAttribute('aria-label')")
                    == "Close dialog"
                )
                page.keyboard.press("Escape")
                assert page.get_by_role("dialog").count() == 0
                assert page.evaluate("document.activeElement.id") == "modal-trigger"

                toggle = page.get_by_role("button", name="Toggle navigation")
                assert toggle.is_visible()
                toggle.click()
                assert toggle.get_attribute("aria-expanded") == "true"
                assert page.get_by_role("link", name="Home").is_visible()
                page.emulate_media(color_scheme="dark")
                dark_bg = page.evaluate(
                    "getComputedStyle(document.documentElement).getPropertyValue('--ui-bg').trim()"
                )
                assert dark_bg == "#0f172a"
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                assert page_errors == []
                assert console_errors == []
                assert validation_statuses == [422]
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
