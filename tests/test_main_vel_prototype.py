"""Prototype: main.vel composition root, manifest entries, HTML copies, template helper, dev alias."""

import asyncio
import json
import re
from pathlib import Path

import pytest

from teloce.build import build_project
from teloce.build.memory import build_in_memory
from teloce.integrations import entry_tags, jinja_globals

APP = "<template><h1>hi</h1></template>\n<script>export default {};</script>\n"
MAIN = "<StrictMode>\n  <Router>\n    <App />\n  </Router>\n</StrictMode>\n"
PAGE = '<!doctype html><div id="app"></div>\n<script type="module" src="{{ url_for(\'static\', filename=\'js/main.vel\') }}"></script>\n<script src="/static/other.js"></script>\n'


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "static" / "js" / "components").mkdir(parents=True)
    (tmp_path / "templates").mkdir()
    (tmp_path / "static" / "js" / "main.vel").write_text(MAIN, encoding="utf-8")
    (tmp_path / "static" / "js" / "App.vel").write_text(APP, encoding="utf-8")
    (tmp_path / "templates" / "index.html").write_text(PAGE, encoding="utf-8")
    return tmp_path


def entries(dist: Path) -> dict:
    return json.loads((dist / "manifest.json").read_text(encoding="utf-8"))["entries"]


def test_main_vel_exports_mount_and_does_not_mount_by_default(project):
    build_project(project, options={"dev": True})
    code = (project / "dist/static/js/main.js").read_text(encoding="utf-8")
    assert "export const mount" in code and "export const hydrate" in code
    assert "queueMicrotask" not in code  # the HTML shell calls mount("#app")
    assert entries(project / "dist")["main"]["file"] == "static/js/main.js"


def test_self_mount_is_an_opt_in(project):
    build_project(project, options={"dev": True, "self_mount": True})
    code = (project / "dist/static/js/main.js").read_text(encoding="utf-8")
    assert "queueMicrotask" in code and "data-teloce-ssr" in code


def test_router_wrapper_imports_the_generated_router_when_pages_exist(project):
    (project / "static/js/pages").mkdir()
    (project / "static/js/pages/Home.vel").write_text(APP, encoding="utf-8")
    (project / "static/js/main.vel").write_text('<Router mode="history" base="/app"><App /></Router>', encoding="utf-8")
    build_project(project, options={"dev": True})
    code = (project / "dist/static/js/main.js").read_text(encoding="utf-8")
    assert 'import __teloceRouterModule from "./router.js"' in code
    router = (project / "dist/static/js/router.js").read_text(encoding="utf-8")
    assert '"history"' in router and '"/app"' in router


def test_production_entry_is_hashed_and_listed_in_the_manifest(project):
    build_project(project, options={"hash_assets": True, "minify": False})
    entry = entries(project / "dist")["main"]
    assert re.fullmatch(r"static/js/main\.[0-9a-f]{8}\.js", entry["file"])
    assert entry["source"] == "static/js/main.vel" and entry["wrappers"] == ["StrictMode", "Router"]
    assert (project / "dist" / entry["file"]).is_file()


def test_html_copies_are_rewritten_and_sources_are_never_touched(project):
    original = (project / "templates/index.html").read_bytes()
    build_project(project, options={"hash_assets": True, "minify": False, "html": ["templates/index.html"]})
    assert (project / "templates/index.html").read_bytes() == original
    copy = (project / "dist/templates/index.html").read_text(encoding="utf-8")
    assert re.search(r"filename='js/main\.[0-9a-f]{8}\.js'", copy) and "main.vel" not in copy
    assert '<script src="/static/other.js"></script>' in copy  # other scripts are left alone


def test_unknown_and_ambiguous_names_are_clear_errors(project):
    (project / "static/js/main.vel").write_text("<Router><Aap /></Router>", encoding="utf-8")
    with pytest.raises(ValueError, match=r'no component named "Aap".*did you mean App'):
        build_project(project, options={"dev": True})
    (project / "static/js/main.vel").write_text(MAIN, encoding="utf-8")
    (project / "static/js/components/App.vel").write_text(APP, encoding="utf-8")
    with pytest.raises(ValueError, match="ambiguous"):
        build_project(project, options={"dev": True})


def test_an_ordinary_main_vel_component_is_untouched(tmp_path):
    (tmp_path / "static" / "js").mkdir(parents=True)
    (tmp_path / "static/js/main.vel").write_text(APP, encoding="utf-8")
    build_project(tmp_path, options={"dev": True})
    assert "entries" not in json.loads((tmp_path / "dist/manifest.json").read_text(encoding="utf-8"))


def test_entry_tags_and_jinja_global(project):
    build_project(project, options={"hash_assets": True, "extract_css": True, "minify": False})
    manifest = json.loads((project / "dist/manifest.json").read_text(encoding="utf-8"))
    html = str(entry_tags(manifest, nonce='a"b'))
    assert re.search(r'<script type="module" src="/static/js/main\.[0-9a-f]{8}\.js" nonce="a&quot;b"></script>', html)
    assert 'src="/static/js/main.vel"' in str(entry_tags(manifest, dev=True))
    assert jinja_globals(manifest)["teloce_entry"]("main").__html__() == str(entry_tags(manifest))
    with pytest.raises(KeyError, match="no-such"):
        entry_tags(manifest, "no-such")


def run_asgi(app, path, root_path=""):
    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request"}

    asyncio.run(app({"type": "http", "path": path, "root_path": root_path, "method": "GET", "headers": []}, receive, send))
    return sent


def test_memory_build_serves_the_literal_vel_url_as_javascript(project):
    build = build_in_memory(project, {"dev": True})
    sent = run_asgi(build.asgi_app("static"), "/js/main.vel")
    assert sent[0]["status"] == 200 and dict(sent[0]["headers"])[b"content-type"].startswith(b"text/javascript")
    assert sent[1]["body"] == build.files["static/js/main.js"]


def test_asgi_app_works_when_mounted_under_a_prefix(project):
    """Regression: Starlette and FastAPI keep the mount prefix in scope["path"] and set root_path."""
    build = build_in_memory(project, {"dev": True})
    sent = run_asgi(build.asgi_app("static"), "/static/js/App.js", root_path="/static")
    assert sent[0]["status"] == 200
