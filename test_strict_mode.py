"""StrictMode: the development double mount and its warnings, run in Node with jsdom."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from teloce.build import build_project

JSDOM = Path(__file__).resolve().parents[1] / "node_modules/jsdom/lib/api.js"

SCRIPT = """
import {{ JSDOM }} from {jsdom};
const dom = new JSDOM('<div id="app"></div>', {{ url: "https://example.test/" }});
for (const key of ["window", "document", "location", "history", "Node", "HTMLElement", "CustomEvent"])
  globalThis[key] = dom.window[key];
globalThis.hooks = [];
const warnings = [];
console.warn = (message) => warnings.push(String(message));
console.info = () => {{}};
const {{ mount }} = await import({entry});
mount("#app");
await new Promise((resolve) => setTimeout(resolve, 50));
process.stdout.write(JSON.stringify({{ hooks: globalThis.hooks, warnings }}));
process.exit(0);
"""


def run(tmp_path: Path, script: str, *, dev: bool = True, strict: bool = True) -> dict:
    """Build an app whose App.vel has the given script body, mount it and report what happened."""
    if not shutil.which("node") or not JSDOM.exists():
        pytest.skip("Run npm ci for the Node DOM regression dependencies")
    source = tmp_path / "static/js"
    source.mkdir(parents=True)
    (source / "main.vel").write_text("<StrictMode><App /></StrictMode>" if strict else "<App />\n", encoding="utf-8")
    (source / "App.vel").write_text(
        f"<template><p>{{{{ value }}}}</p></template>\n<script>export default {{ {script} }};</script>\n",
        encoding="utf-8",
    )
    result = build_project(tmp_path, options={"dev": dev, "minify": False})
    assert not result["failed"], result["errors"]
    dist = tmp_path / "dist"
    (dist / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    runner = tmp_path / "run.mjs"
    runner.write_text(
        SCRIPT.format(jsdom=repr(JSDOM.as_uri()), entry=repr((dist / "static/js/main.js").as_uri())),
        encoding="utf-8",
    )
    done = subprocess.run(["node", str(runner)], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


HOOKS = 'data() { return { value: 1 }; }, mounted() { hooks.push("mounted"); }, unmounted() { hooks.push("unmounted"); }'


def test_development_mounts_unmounts_and_mounts_again(tmp_path):
    assert run(tmp_path, HOOKS)["hooks"] == ["mounted", "unmounted", "mounted"]


def test_production_mounts_once(tmp_path):
    assert run(tmp_path, HOOKS, dev=False)["hooks"] == ["mounted"]


def test_without_strict_mode_mounts_once(tmp_path):
    assert run(tmp_path, HOOKS, strict=False)["hooks"] == ["mounted"]


LEAKY = """data() { return { value: 1 }; },
mounted() { setInterval(() => {}, 1000); window.addEventListener("resize", () => {});
  document.addEventListener("keydown", () => {}); }"""


def test_warns_about_leftover_interval_and_listeners(tmp_path):
    warnings = "\n".join(run(tmp_path, LEAKY)["warnings"])
    assert "1 interval(s) still running" in warnings
    assert "resize" in warnings and "keydown" in warnings


def test_clean_component_is_not_reported(tmp_path):
    clean = """data() { return { value: 1 }; },
mounted() { this.tick = () => {}; this.timer = setInterval(this.tick, 1000); window.addEventListener("resize", this.tick); },
unmounted() { clearInterval(this.timer); window.removeEventListener("resize", this.tick); }"""
    warnings = "\n".join(run(tmp_path, clean)["warnings"])
    # jsdom's selector engine adds its own mouse listeners, so only check for ours.
    assert "interval" not in warnings and "resize" not in warnings


def test_warns_once_about_an_impure_computed(tmp_path):
    impure = "computed: { value() { globalThis.calls = (globalThis.calls || 0) + 1; return globalThis.calls; } }"
    warnings = run(tmp_path, impure)["warnings"]
    assert len([w for w in warnings if 'computed "value"' in w]) == 1


def test_pure_computed_is_not_reported(tmp_path):
    warnings = run(tmp_path, "computed: { value() { return 1; } }")["warnings"]
    assert not [w for w in warnings if "computed" in w]
