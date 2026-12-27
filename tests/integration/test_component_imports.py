"""Production-style nested `.vel` component build tests."""

import functools
import http.server
import os
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from teloce.build.builder import Builder
from teloce.build.bundler import BundleError, ModuleBundler
from teloce.compiler.compiler import Compiler, compile as compile_component

PARENT = '''
<template><section><Child /></section></template>
<script>
import Child from "./components/Child.vel";
export default { name: "Parent", components: { Child } };
</script>
'''

CHILD = '''
<template><article class="child">{{ message }}</article></template>
<script>export default { data() { return { message: "Loaded child" }; } };</script>
<style scoped>.child { color: purple; }</style>
'''


def test_nested_vel_components_are_resolved_and_mounted():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        parent = root / "static" / "js" / "App.vel"
        child = root / "static" / "js" / "components" / "Child.vel"
        child.parent.mkdir(parents=True)
        parent.write_text(PARENT, encoding="utf-8")
        child.write_text(CHILD, encoding="utf-8")

        result = Builder({"dev": True}).build(root)
        assert result["failed"] == 0, result["errors"]
        assert result["compiled"] == 2
        assert result["dependencies"]["static/js/App.vel"] == ["static/js/components/Child.vel"]
        manifest = (root / "dist" / "manifest.json").read_text(encoding="utf-8")
        assert "static/js/components/Child.vel" in manifest

        parent_js = root / "dist" / "static" / "js" / "App.js"
        child_js = root / "dist" / "static" / "js" / "components" / "Child.js"
        parent_code = parent_js.read_text(encoding="utf-8")
        assert 'import Child from "./components/Child.js";' in parent_code
        assert '"Child": Child' in parent_code
        assert "__teloceCreateCompiledComponent" in parent_code
        assert "__readProps" not in parent_code
        assert child_js.exists()

        for generated in (parent_js, child_js):
            checked = subprocess.run(["node", "--check", str(generated)], capture_output=True, text=True, check=False)
            assert checked.returncode == 0, checked.stderr


def test_missing_vel_component_import_fails_the_build():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "static" / "js" / "App.vel"
        source.parent.mkdir(parents=True)
        source.write_text(PARENT, encoding="utf-8")

        result = Builder().build(root)
        assert result["failed"] == 1
        assert result["compiled"] == 0
        assert "Component import not found" in result["errors"][0]["error"]


@pytest.mark.parametrize(
    "build_options",
    [{"dev": True}, {"mode": "production"}, {"standalone": True}],
    ids=["dev", "production", "standalone"],
)
def test_component_v_model_passes_value_and_applies_emitted_update(tmp_path: Path, build_options):
    source_dir = tmp_path / "static" / "js"
    source_dir.mkdir(parents=True)
    child_source = (
        '<template><div><input @input="draft = $event.target.value">'
        '<button @click="$emit(\'update:modelValue\', draft)">save</button>'
        '<output>{{ modelValue }}</output></div></template>'
        '<script>export default { props: ["modelValue"], data() { return { draft: "" }; } };</script>'
    )
    app_source = (
        '<template><main><Child v-model="value" /></main></template>'
        '<script>import Child from "./Child.vel"; '
        'export default { data() { return { value: "initial" }; } };</script>'
    )

    if build_options.get("standalone"):
        child_result = Compiler({"source_maps": False}).compile(child_source, "Child.vel")
        app_result = Compiler({"source_maps": False}).compile(app_source, "App.vel")
        assert child_result["success"] is True, child_result["diagnostics"]
        assert app_result["success"] is True, app_result["diagnostics"]
        (source_dir / "Child.js").write_text(child_result["code"], encoding="utf-8")
        (source_dir / "App.js").write_text(app_result["code"], encoding="utf-8")
    else:
        (source_dir / "Child.vel").write_text(child_source, encoding="utf-8")
        (source_dir / "App.vel").write_text(app_source, encoding="utf-8")
        result = Builder({"source_maps": False, **build_options}).build(tmp_path)
        assert result["failed"] == 0, result["errors"]

    output_dir = source_dir if build_options.get("standalone") else tmp_path / "dist" / "static" / "js"
    app_module = (output_dir / "App.js").as_uri()
    jsdom_module = (Path(__file__).resolve().parents[2] / "node_modules/jsdom/lib/api.js").as_uri()
    script = tmp_path / "model-check.mjs"
    script.write_text(
        "import assert from 'node:assert/strict';\n"
        f"import {{ JSDOM }} from {jsdom_module!r};\n"
        f"import {{ mount }} from {app_module!r};\n"
        "const dom = new JSDOM('<!doctype html><main id=\"app\"></main>');\n"
        "for (const name of ['window', 'document', 'CustomEvent', 'Node', 'HTMLElement', 'MutationObserver']) "
        "globalThis[name] = dom.window[name];\n"
        "const app = mount(document.querySelector('#app'));\n"
        "const input = document.querySelector('input');\n"
        "assert.equal(document.querySelector('output').textContent, 'initial');\n"
        "input.value = 'changed';\n"
        "input.dispatchEvent(new window.Event('input', { bubbles: true }));\n"
        "for (let i = 0; i < 12; i += 1) await Promise.resolve();\n"
        "assert.equal(app.state.value, 'initial', 'native child input does not update the parent model');\n"
        "document.querySelector('button').click();\n"
        "for (let i = 0; i < 12; i += 1) await Promise.resolve();\n"
        "assert.equal(app.state.value, 'changed');\n"
        "assert.equal(document.querySelector('output').textContent, 'changed');\n"
        "app.unmount();\n"
        "dom.window.close();\n",
        encoding="utf-8",
    )
    checked = subprocess.run(["node", str(script)], capture_output=True, text=True, check=False)
    assert checked.returncode == 0, checked.stdout + checked.stderr


@pytest.mark.skipif(
    os.environ.get("TELOCE_BROWSER_TESTS") != "1",
    reason="Set TELOCE_BROWSER_TESTS=1 to run browser regressions",
)
@pytest.mark.parametrize(
    "build_options",
    [{"dev": True}, {"mode": "production"}],
    ids=["dev", "production"],
)
def test_component_v_model_in_chromium(tmp_path: Path, build_options):
    sync_api = pytest.importorskip("playwright.sync_api")
    source_dir = tmp_path / "static" / "js"
    source_dir.mkdir(parents=True)
    (source_dir / "Child.vel").write_text(
        '<template><div><input @input="draft = $event.target.value">'
        '<button @click="$emit(\'update:modelValue\', draft)">save</button>'
        '<output>{{ modelValue }}</output></div></template>'
        '<script>export default { props: ["modelValue"], data() { return { draft: "" }; } };</script>',
        encoding="utf-8",
    )
    (source_dir / "App.vel").write_text(
        '<template><main><Child v-model="value" /></main></template>'
        '<script>import Child from "./Child.vel"; '
        'export default { data() { return { value: "initial" }; } };</script>',
        encoding="utf-8",
    )

    result = Builder({"source_maps": False, **build_options}).build(tmp_path)
    assert result["failed"] == 0, result["errors"]

    dist_dir = tmp_path / "dist"
    (dist_dir / "index.html").write_text(
        '<!doctype html><main id="app"></main><script type="module">'
        'import { mount } from "/static/js/App.js"; mount(document.querySelector("#app"));'
        "</script>",
        encoding="utf-8",
    )
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(dist_dir)),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page_errors = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator("output").wait_for()
                assert page.locator("output").inner_text() == "initial"
                page.locator("input").fill("changed")
                assert page.locator("output").inner_text() == "initial"
                page.get_by_role("button", name="save").click()
                assert page.locator("output").inner_text() == "changed"
                assert page_errors == []
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize(
    "build_options",
    [{"dev": True}, {"mode": "production"}],
    ids=["dev", "production"],
)
def test_teloce_ui_import_builds_only_requested_component(tmp_path: Path, build_options):
    source_dir = tmp_path / "static" / "js"
    source_dir.mkdir(parents=True)
    (source_dir / "App.vel").write_text(
        '<template><main><UiButton>Continue</UiButton></main></template>'
        '<script>import { UiButton } from "teloce/ui"; '
        'export default { components: { UiButton } };</script>',
        encoding="utf-8",
    )

    result = Builder({"source_maps": False, **build_options}).build(tmp_path)

    assert result["failed"] == 0, result["errors"]
    modules = list((tmp_path / "dist" / "static" / "js").glob("App*.js"))
    app = "\n".join(module.read_text(encoding="utf-8") for module in modules)
    assert 'from "teloce/ui"' not in app
    if build_options.get("dev"):
        assert 'import UiButton from "./_teloce/ui/components/UiButton.js";' in app
    assert (tmp_path / "dist" / "static" / "js" / "_teloce" / "ui" / "components" / "UiButton.js").is_file()
    assert not (
        tmp_path / "dist" / "static" / "js" / "_teloce" / "ui" / "components" / "UiInput.js"
    ).exists()


@pytest.mark.parametrize("name", ["Button", "Input"])
def test_native_element_name_collision_is_rejected_by_compiler(tmp_path: Path, name: str):
    source_dir = tmp_path / "static" / "js"
    source_dir.mkdir(parents=True)
    (source_dir / f"{name}.vel").write_text("<template><div>component</div></template>", encoding="utf-8")
    (source_dir / "App.vel").write_text(
        f'<template><main><{name} /></main></template>'
        f'<script>import {name} from "./{name}.vel"; export default {{}};</script>',
        encoding="utf-8",
    )

    result = Builder({"dev": True, "source_maps": False}).build(tmp_path)

    assert result["failed"] == 1
    assert any(
        name in error["error"] and "native HTML element" in error["error"]
        for error in result["errors"]
    )


def test_pages_directory_automatically_generates_an_spa_router():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        pages = root / "static" / "js" / "pages"
        pages.mkdir(parents=True)
        (pages / "HomePage.vel").write_text(
            "<template><main>Home</main></template>",
            encoding="utf-8",
        )
        (pages / "SettingsPage.vel").write_text(
            "<template><main>Settings</main></template>",
            encoding="utf-8",
        )

        result = Builder({"dev": True, "clean": True, "source_maps": False}).build(root)

        assert result["failed"] == 0, result["errors"]
        assert result["spa"] is True
        router = root / "dist" / "static" / "js" / "router.js"
        assert router.exists()
        source = router.read_text(encoding="utf-8")
        assert 'path: "/"' in source
        assert 'path: "/settings"' in source
        assert 'import HomePage from "./pages/HomePage.js";' in source


def test_hashed_spa_router_imports_stable_page_aliases():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        pages = root / "static" / "js" / "pages"
        pages.mkdir(parents=True)
        (pages / "HomePage.vel").write_text(
            "<template><main>Release home</main></template>",
            encoding="utf-8",
        )

        result = Builder({
            "mode": "production",
            "production": True,
            "clean": True,
            "source_maps": False,
        }).build(root)

        assert result["failed"] == 0, result["errors"]
        router = root / "dist" / "static" / "js" / "router.js"
        stable_page = root / "dist" / "static" / "js" / "pages" / "HomePage.js"
        hashed_pages = list((root / "dist" / "static" / "js" / "pages").glob("HomePage.*.js"))
        assert stable_page.exists()
        assert hashed_pages
        source = router.read_text(encoding="utf-8")
        assert 'import HomePage from "./pages/HomePage.js";' in source
        assert hashed_pages[0].name not in source


def test_production_build_can_clean_and_hash_assets():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "static" / "js" / "App.vel"
        source.parent.mkdir(parents=True)
        source.write_text("<template><div>Release</div></template>", encoding="utf-8")
        stale = root / "dist" / "old.js"
        stale.parent.mkdir(parents=True)
        stale.write_text("stale", encoding="utf-8")

        result = Builder({"clean": True, "hash_assets": True, "minify": True}).build(root)
        assert result["failed"] == 0, result["errors"]
        assert not stale.exists()
        generated = list((root / "dist" / "static" / "js").glob("App.*.js"))
        assert len(generated) == 1
        assert generated[0].stem.startswith("App.")


def test_release_build_extracts_shared_component_glue_and_styles(tmp_path: Path):
    source_dir = tmp_path / "static" / "js"
    source_dir.mkdir(parents=True)
    (source_dir / "Child.vel").write_text(
        '<template><button @click="$emit(\'press\')">{{ label }}</button></template>'
        '<script>export default { props: { label: { default: "Child" } } };</script>'
        '<style scoped>button { color: purple; }</style>',
        encoding="utf-8",
    )
    (source_dir / "App.vel").write_text(
        '<template><main><Child label="Ready" /></main></template>'
        '<script>import Child from "./Child.vel"; export default {};</script>'
        '<style scoped>main { padding: 1rem; }</style>',
        encoding="utf-8",
    )
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "index.html").write_text(
        '<!doctype html><html><head></head><body><div id="app"></div>'
        '<script type="module" src="/static/js/App.js"></script></body></html>',
        encoding="utf-8",
    )

    result = Builder({"mode": "production", "source_maps": False, "bundle": False}).build(tmp_path)

    assert result["failed"] == 0, result["errors"]
    runtime = next((tmp_path / "dist" / "static").glob("teloce-runtime.*.js"))
    generated = list((tmp_path / "dist" / "static" / "js").glob("*.js"))
    app = next(path for path in generated if path.name.startswith("App.") and path.name != "App.js")
    css = list((tmp_path / "dist" / "static" / "js").glob("*.css"))
    assert runtime.exists()
    assert app.stat().st_size < 10_000
    assert "__teloceCreateCompiledComponent" in app.read_text(encoding="utf-8")
    assert "const __patch =" not in app.read_text(encoding="utf-8")
    assert css and all("padding:1rem" in path.read_text(encoding="utf-8") or "color:purple" in path.read_text(encoding="utf-8") for path in css)
    index = (tmp_path / "dist" / "index.html").read_text(encoding="utf-8")
    assert app.name in index
    assert all(path.name in index for path in css)
    for path in [runtime, *generated]:
        checked = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True, check=False)
        assert checked.returncode == 0, f"{path}: {checked.stderr}"


def test_build_writes_size_report_and_threshold_warnings():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "static" / "js" / "App.vel"
        source.parent.mkdir(parents=True)
        source.write_text("<template><div>Release</div></template>", encoding="utf-8")

        result = Builder({"report": "metrics.json", "max_asset_size": 1}).build(root)
        report = root / "dist" / "metrics.json"
        assert result["mode"] == "production"
        assert report.exists()
        assert result["total_bytes"] > 1
        assert result["size_warnings"]
        assert '"total_bytes"' in report.read_text(encoding="utf-8")


def test_generated_css_is_present_in_the_asset_map():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "static" / "js" / "App.vel"
        source.parent.mkdir(parents=True)
        source.write_text(
            "<template><main>Styled</main></template>"
            "<style scoped>main { color: purple; }</style>",
            encoding="utf-8",
        )

        result = Builder({"dev": True}).build(root)

        assert result["failed"] == 0, result["errors"]
        assert result["asset_map"]["static/js/App.js"] == "static/js/App.js"
        assert result["asset_map"]["static/js/App.css"] == "static/js/App.css"


def test_manifest_keeps_duplicate_component_stems_discoverable():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "static" / "js" / "pages").mkdir(parents=True)
        (root / "static" / "js" / "App.vel").write_text(
            "<template><main>Root</main></template>", encoding="utf-8"
        )
        (root / "static" / "js" / "pages" / "App.vel").write_text(
            "<template><main>Page</main></template>", encoding="utf-8"
        )

        result = Builder({"dev": True, "clean": True}).build(root)

        assert result["failed"] == 0, result["errors"]
        assert set(result["components"]) == {
            "App",
            "App@static/js/pages/App.vel",
        }
        assert result["components"]["App@static/js/pages/App.vel"]["name"] == "App"


def test_custom_static_directory_copies_non_component_assets():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source_dir = root / "client" / "js"
        source_dir.mkdir(parents=True)
        (root / "client" / "images").mkdir(parents=True)
        (root / "client" / "images" / "logo.svg").write_text("<svg/>", encoding="utf-8")
        (source_dir / "App.vel").write_text(
            '<template><img src="/client/images/logo.svg">Ready</template>',
            encoding="utf-8",
        )

        result = Builder({
            "dev": True,
            "static_dir": "client",
            "hash_assets": True,
        }).build(root)

        assert result["failed"] == 0, result["errors"]
        image = next((root / "dist" / "client" / "images").glob("logo.*.svg"))
        assert image.exists()
        assert result["asset_map"]["client/images/logo.svg"].endswith(image.name)


def test_incremental_cache_invalidates_when_build_options_change():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "static" / "js" / "App.vel"
        source.parent.mkdir(parents=True)
        source.write_text("<template><main>Cached</main></template>", encoding="utf-8")

        first = Builder({"dev": True, "minify": False}).build(root)
        assert first["compiled"] == 1
        second = Builder({"dev": True, "minify": True}).build(root)

        assert second["compiled"] == 1
        assert second["cache_hits"] == 0


def test_incremental_dev_build_reuses_unchanged_components_and_invalidates_dependents():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        js = root / "static" / "js"
        js.mkdir(parents=True)
        child = js / "Child.vel"
        app = js / "App.vel"
        child.write_text("<template><span>Child</span></template>", encoding="utf-8")
        app.write_text('<template><Child /></template><script>\nimport Child from "./Child.vel";\n</script>', encoding="utf-8")
        first = Builder({"dev": True}).build(root)
        assert first["compiled"] == 2
        second = Builder({"dev": True}).build(root)
        assert second["compiled"] == 0
        assert second["cache_hits"] == 2
        child.write_text("<template><span>Changed</span></template>", encoding="utf-8")
        third = Builder({"dev": True}).build(root)
        assert third["compiled"] == 2
        assert third["cache_hits"] == 0


def test_shared_runtime_build_emits_one_helper_module_and_imports_it():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source_dir = root / "static" / "js"
        source_dir.mkdir(parents=True)
        (source_dir / "App.vel").write_text(
            "<template><div>Use `.vel` safely; ${templateText}</div></template>",
            encoding="utf-8",
        )
        result = Builder({"shared_runtime": True, "dev": False}).build(root)
        assert result["failed"] == 0, result["errors"]
        runtime = root / "dist" / "static" / "teloce-runtime.js"
        app = root / "dist" / "static" / "js" / "App.js"
        assert runtime.exists()
        app_source = app.read_text(encoding="utf-8")
        assert "../teloce-runtime.js" in app_source
        assert "__teloceCreateCompiledComponent" in app_source
        assert "const __patch =" not in app_source
        assert "const __reactive =" not in app_source
        assert result["runtime"] == "static/teloce-runtime.js"
        completed = subprocess.run(
            ["node", "--input-type=module", "-e", (
                "const url = new URL(" + repr(app.as_uri()) + ");"
                "const module = await import(url);"
                "if (typeof module.mount !== 'function') process.exit(2);"
            )],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr


def test_lazy_component_import_emits_dynamic_chunk_loader():
    source = '''<template><Child /></template><script>
import Child from "./Child.vel";
</script>'''
    result = compile_component(source, filename="App.vel", source_maps=False,
                     component_imports={"Child": "./Child.js"},
                     lazy_components=["Child"])
    assert result["success"]
    assert 'import("./Child.js")' in result["code"]
    assert "const Child = __teloceLazy" in result["code"]
    assert result["code"].count("const Child = __teloceLazy") == 1
    assert 'import Child from "./Child.js"' not in result["code"]


def test_production_tree_shaking_removes_unused_local_component_imports():
    source = '''<template><Used /></template><script>
import Used from "./Used.vel";
import Unused from "./Unused.vel";
</script>'''
    result = compile_component(source, filename="App.vel", source_maps=False,
                               component_imports={"Used": "./Used.js", "Unused": "./Unused.js"},
                               tree_shake=True)
    assert result["success"]
    assert 'import Used from "./Used.js"' in result["code"]
    assert 'import Unused from "./Unused.js"' not in result["code"]


def test_tree_shaking_does_not_select_filters_from_javascript_strings():
    source = '''<template><p>{{ name }}</p></template><script>
export default { data() { return { name: "a | orderBy" }; } };
</script>'''
    result = compile_component(source, filename="App.vel", source_maps=False,
                               tree_shake=True)
    assert result["success"]
    assert '"orderBy":' not in result["code"]


def test_hash_assets_fingerprints_static_files_and_rewrites_dev_entrypoint():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "static" / "js" / "App.vel"
        source.parent.mkdir(parents=True)
        (root / "static" / "images").mkdir(parents=True)
        (root / "static" / "images" / "logo.svg").write_text("<svg/>", encoding="utf-8")
        source.write_text("<template><div>Release</div></template>", encoding="utf-8")
        (root / "templates").mkdir()
        (root / "templates" / "index.html").write_text(
            '<img src="/static/images/logo.svg"><script type="module" src="/static/js/App.js"></script>',
            encoding="utf-8",
        )

        result = Builder({"dev": True, "hash_assets": True}).build(root)
        assert result["failed"] == 0, result["errors"]
        image = next((root / "dist" / "static" / "images").glob("logo.*.svg"))
        generated = next((root / "dist" / "static" / "js").glob("App.*.js"))
        html = (root / "dist" / "index.html").read_text(encoding="utf-8")
        assert image.name in html
        assert generated.name in html
        assert result["asset_map"]["static/images/logo.svg"].endswith(image.name)


def test_build_writes_valid_source_maps_when_enabled():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "static" / "js" / "App.vel"
        source.parent.mkdir(parents=True)
        source.write_text("<template><div>Release</div></template>", encoding="utf-8")

        result = Builder({"source_maps": True}).build(root)
        assert result["failed"] == 0, result["errors"]
        source_map = root / "dist" / "static" / "js" / "App.js.map"
        assert source_map.exists()
        assert '"version": 3' in source_map.read_text(encoding="utf-8")
        assert "sourceMappingURL=App.js.map" in (root / "dist" / "static" / "js" / "App.js").read_text(encoding="utf-8")


def test_component_props_slots_events_and_dynamic_components_compile():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        parent = root / "static" / "js" / "App.vel"
        child = root / "static" / "js" / "components" / "Child.vel"
        parent.parent.mkdir(parents=True)
        child.parent.mkdir(parents=True)
        parent.write_text('''
<template>
  <Child title="Hello" :value="count" @save="onSave"><strong>Slot content</strong></Child>
  <component :is="activeComponent" />
</template>
<script>
import Child from "./components/Child.vel";
export default { data() { return { count: 1, activeComponent: "Child" }; }, methods: { onSave() {} } };
</script>
''', encoding="utf-8")
        child.write_text('''
<template><article><h2>{{ title }}</h2><slot /></article></template>
<script>
export default { props: ["title", "value"], methods: { save() { this.$emit("save", this.value); } } };
</script>
''', encoding="utf-8")

        result = Builder({"dev": True}).build(root)
        assert result["failed"] == 0, result["errors"]
        code = (root / "dist" / "static" / "js" / "App.js").read_text(encoding="utf-8")
        assert "data-teloce-is" in code
        assert "__teloceCreateCompiledComponent" in code
        assert "data-teloce-is" in code
        checked = subprocess.run(
            ["node", "--check", str(root / "dist" / "static" / "js" / "App.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        assert checked.returncode == 0, checked.stderr


def test_named_slots_and_child_prop_updates_are_emitted():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        parent = root / "static" / "js" / "App.vel"
        child = root / "static" / "js" / "components" / "Child.vel"
        parent.parent.mkdir(parents=True)
        child.parent.mkdir(parents=True)
        parent.write_text('''<template><Child :title="title"><strong slot="heading">Heading</strong></Child></template><script>import Child from "./components/Child.vel"; export default { data() { return { title: "One" }; }, components: { Child } };</script>''', encoding="utf-8")
        child.write_text('''<template><article><slot name="heading"></slot><h1>{{ title }}</h1></article></template><script>export default { props: { title: { type: String, required: true } } };</script>''', encoding="utf-8")
        result = Builder({"dev": True}).build(root)
        assert result["failed"] == 0, result["errors"]
        code = (root / "dist" / "static" / "js" / "App.js").read_text(encoding="utf-8")
        assert "__teloceCreateCompiledComponent" in code


def test_production_bundle_resolves_nested_components_and_is_valid_js():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        parent = root / "static" / "js" / "App.vel"
        child = root / "static" / "js" / "components" / "Child.vel"
        child.parent.mkdir(parents=True)
        parent.write_text('<template><Child /></template><script>import Child from "./components/Child.vel"; export default {};</script>', encoding="utf-8")
        child.write_text('<template><p>Bundled</p></template>', encoding="utf-8")
        result = Builder({"bundle": True, "source_maps": False}).build(root)
        assert result["failed"] == 0, result["errors"]
        bundle = root / "dist" / "static" / "js" / "App.bundle.js"
        assert bundle.exists()
        checked = subprocess.run(["node", "--check", str(bundle)], capture_output=True, text=True, check=False)
        assert checked.returncode == 0, checked.stderr


def test_hashed_production_bundle_updates_entrypoint_and_asset_warnings():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source_dir = root / "static" / "js"
        source_dir.mkdir(parents=True)
        (root / "static" / "images").mkdir(parents=True)
        (root / "static" / "images" / "logo.svg").write_text("<svg/>", encoding="utf-8")
        (source_dir / "App.vel").write_text(
            '<template><main><img src="/static/images/logo.svg">Release</main></template>',
            encoding="utf-8",
        )
        (root / "templates").mkdir()
        (root / "templates" / "index.html").write_text(
            '<main id="app"></main><script type="module" src="/static/js/App.js"></script>',
            encoding="utf-8",
        )

        result = Builder({
            "mode": "production",
            "bundle": True,
            "source_maps": False,
            "max_asset_size": 1,
        }).build(root)

        assert result["failed"] == 0, result["errors"]
        bundle = root / "dist" / result["bundle"]
        assert bundle.exists()
        assert "." in bundle.stem
        html = (root / "dist" / "index.html").read_text(encoding="utf-8")
        assert bundle.name in html
        assert "/static/js/App.js" not in html
        assert result["asset_bytes"] >= 1
        assert any(item["output"].endswith(".svg") for item in result["size_warnings"])
        checked = subprocess.run(["node", "--check", str(bundle)], capture_output=True, text=True, check=False)
        assert checked.returncode == 0, checked.stderr


def test_bundler_supports_namespace_imports_and_reports_escape_errors():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "entry.js").write_text('import * as helper from "./helper.js"; export default helper;', encoding="utf-8")
        (root / "helper.js").write_text('export const value = 1;', encoding="utf-8")
        bundle = ModuleBundler(root).bundle("entry.js")
        assert "const helper = __teloce_modules['helper.js'];" in bundle.read_text(encoding="utf-8")

        (root / "escape.js").write_text('import value from "../outside.js"; export default value;', encoding="utf-8")
        try:
            ModuleBundler(root).bundle("escape.js")
        except BundleError as error:
            assert "escapes output directory" in str(error)
        else:
            raise AssertionError("expected an actionable BundleError")

        (root / "external.js").write_text('import runtime from "some-runtime"; export default runtime;', encoding="utf-8")
        try:
            ModuleBundler(root).bundle("external.js")
        except BundleError as error:
            assert "External import" in str(error)
        else:
            raise AssertionError("expected an external-import BundleError")


def test_named_vel_imports_preserve_named_import_syntax():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        parent = root / "static" / "js" / "App.vel"
        child = root / "static" / "js" / "components" / "Child.vel"
        child.parent.mkdir(parents=True)
        parent.write_text(
            '<template><Alias /></template><script>import { Button as Alias } from "./components/Child.vel"; export default {};</script>',
            encoding="utf-8",
        )
        child.write_text(
            '<template><p>Named</p></template><script>export const Button = {}; export default {};</script>',
            encoding="utf-8",
        )
        result = Builder({"source_maps": False}).build(root)
        assert result["failed"] == 0, result["errors"]
        parent_code = (root / "dist" / "static" / "js" / "App.js").read_text(encoding="utf-8")
        assert 'import { Button as Alias } from "./components/Child.js";' in parent_code
