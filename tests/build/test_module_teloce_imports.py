"""Package-style ``teloce/...`` imports inside plain ``.js`` and ``.ts`` modules (hooks, stores, api helpers)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from teloce.build import build_project
from teloce.build.memory import build_in_memory

COMPONENT = "<template><p>{{ n }}</p></template>\n<script>\nexport default { data() { return { n: 1 }; } };\n</script>\n"
HOOK_JS = (
    'import { createSignal, createComputed } from "teloce/signals";\n'
    "export function useCounter(start = 0) {\n"
    "  const count = createSignal(start);\n"
    "  return { count, double: createComputed(() => count() * 2), inc: () => count(count() + 1) };\n"
    "}\n"
)
HOOK_TS = (
    'import { createSignal } from "teloce/signals";\n'
    "export function useToggle(initial: boolean = false) {\n"
    "  const on = createSignal<boolean>(initial);\n"
    "  return { on, toggle: () => on(!on()) };\n"
    "}\n"
)
API_TS = 'import { http } from "teloce/runtime";\nexport const list = (): Promise<unknown> => http.get("/api/items");\n'
PAGE = (
    "<template><p>{{ n }}</p></template>\n"
    '<script lang="ts">\nimport { useCounter } from "../hooks/useCounter.js";\n'
    'import { useToggle } from "../hooks/useToggle.js";\nimport { list } from "../api/items.js";\n'
    "export default { data() { return { n: 0 }; } };\n</script>\n"
)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def src_project(tmp_path: Path) -> Path:
    write(tmp_path / "src" / "App.vel", COMPONENT)
    write(tmp_path / "src" / "pages" / "HomePage.vel", PAGE)
    write(tmp_path / "src" / "hooks" / "useCounter.js", HOOK_JS)
    write(tmp_path / "src" / "hooks" / "useToggle.ts", HOOK_TS)
    write(tmp_path / "src" / "api" / "items.ts", API_TS)
    return tmp_path


def imports(path: Path) -> list[str]:
    return re.findall(r'from "([^"]+)"', path.read_text(encoding="utf-8"))


def test_ts_and_js_modules_are_rewritten_for_their_own_depth(src_project):
    build_project(src_project, options={"dev": True})
    dist = src_project / "dist"
    assert imports(dist / "src/hooks/useCounter.js") == ["../../static/signals.js"]
    assert imports(dist / "src/hooks/useToggle.js") == ["../../static/signals.js"]
    assert imports(dist / "src/api/items.js") == ["../../static/teloce-runtime.js"]


def test_modules_under_static_js_are_rewritten_too(tmp_path):
    write(tmp_path / "static" / "js" / "App.vel", COMPONENT)
    write(tmp_path / "static" / "js" / "hooks" / "useCounter.js", HOOK_JS)
    build_project(tmp_path, options={"dev": True})
    assert imports(tmp_path / "dist/static/js/hooks/useCounter.js") == ["../../signals.js"]


def test_every_rewritten_specifier_points_at_an_existing_file_in_a_hashed_build(src_project):
    build_project(src_project, options={"hash_assets": True, "minify": False})
    dist = src_project / "dist"
    checked = 0
    for module in ("src/hooks/useCounter.js", "src/hooks/useToggle.js", "src/api/items.js"):
        for specifier in imports(dist / module):
            assert (dist / module).parent.joinpath(specifier).resolve().is_file(), (module, specifier)
            checked += 1
    assert checked == 3
    assert "teloce-runtime." in imports(dist / "src/api/items.js")[0]  # the hashed barrel name


def test_unknown_teloce_modules_and_ordinary_imports_are_left_alone(tmp_path):
    write(tmp_path / "src" / "App.vel", COMPONENT.replace("<script>\n", '<script>\nimport "./util.js";\n'))
    write(tmp_path / "src" / "util.js", 'import x from "teloce/nope";\nimport y from "./other.js";\nexport { x, y };\n')
    write(tmp_path / "src" / "other.js", "export default 1;\n")
    build_project(tmp_path, options={"dev": True})
    assert imports(tmp_path / "dist/src/util.js") == ["teloce/nope", "./other.js"]


def test_runtime_files_are_not_touched(src_project):
    build_project(src_project, options={"dev": True})
    runtime = (src_project / "dist/static/teloce-runtime.js").read_text(encoding="utf-8")
    assert 'from "teloce/' not in runtime and 'from "teloce"' not in runtime


def test_memory_build_contains_the_rewritten_modules(src_project):
    build = build_in_memory(src_project)
    assert b'"../../static/signals.js"' in build.files["src/hooks/useToggle.js"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_built_hooks_actually_run_in_node(src_project):
    build_project(src_project, options={"dev": True})
    script = (
        'import { useToggle } from "./src/hooks/useToggle.js";\n'
        'import { useCounter } from "./src/hooks/useCounter.js";\n'
        "const t = useToggle(false); t.toggle(); const c = useCounter(2); c.inc();\n"
        "await Promise.resolve();  // computed values settle on a microtask\n"
        "console.log(JSON.stringify([t.on(), c.count(), c.double()]));\n"
    )
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=src_project / "dist",
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[true,3,6]"
