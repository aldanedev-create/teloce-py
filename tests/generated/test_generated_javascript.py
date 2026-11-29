"""Build fixture projects with the real compiler and execute the generated JS in Node."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from teloce.build import build_project
from teloce.build.memory import build_in_memory
from teloce.debug import dashboard as dashboard_module
from teloce.router.facade import generate_router
from teloce.server import props_json as safe_props_json
from teloce.server.document import hydrate_script, ppr_bootstrap_script

ROOT = Path(__file__).parents[2]
GENERATED = Path(__file__).parent
NODE_MODULES = ROOT / "node_modules/jsdom/lib/api.js"

# Every documented directive must appear in at least one fixture component.
DIRECTIVES = """<template>
<section data-teloce-scrolly>
  <h1>{{ title }}</h1>
  <p v-text="message"></p>
  <div v-html="trustedHtml"></div>
  <p v-if="show">visible</p><p v-else>hidden</p>
  <p v-else-if="never">never</p>
  <if condition="show"><span>original if</span></if>
  <ul><li v-for="(item, index) in items" :key="item.id">{{ index }}:{{ item.name }}</li></ul>
  <for each="item in items" key="item.id">{{ item.name }}</for>
  <input :model="name">
  <input v-model="name">
  <input type="checkbox" v-model="checked">
  <button @click="increment">increment</button>
  <button v-on:click.stop="increment">stop</button>
  <div :class="{ active: show }" :show="show"></div>
  <div v-bind:class="className" v-show="show"></div>
  <div v-memo="version">{{ version }}</div>
  <article v-step="intro">intro</article>
  <div v-chart-annotation="{ text: note, x: 50 }"></div>
  <div poll="/api/summary" interval="1000" poll-target="summary"></div>
  <div live="demo" live-target="latest"></div>
  <input use:autofocus>
  <div transition:fade="{ duration: 10 }"></div>
  <div in:slide="{ axis: 'x' }"></div>
  <div out:fade></div>
  <div animate:flip></div>
  <div v-data-table="{ rows: items, columns: columns }"></div>
  <div v-virtual-for="row in rows" :key="row.id" item-height="20" overscan="1">{{ row.name }}</div>
</section>
</template>
<script>
export default {
  name: 'Directives',
  props: { title: { type: String, default: 'Matrix' } },
  data() {
    return {
      message: 'hello', trustedHtml: '<b>safe</b>', show: true, never: false,
      name: 'Ada', checked: true, version: 1, note: 'peak', summary: null,
      latest: null, className: 'static', items: [{ id: 1, name: 'one' }, { id: 2, name: 'two' }],
      rows: [{ id: 1, name: 'row' }], columns: [{ key: 'name', label: 'Name' }],
    };
  },
  computed: { doubled() { return this.version * 2; } },
  watch: { name(next) { this.message = next; } },
  methods: { increment() { this.version += 1; } },
  beforeCreate() {}, created() {}, beforeMount() {}, mounted() {},
  beforeUpdate() {}, updated() {}, beforeUnmount() {}, unmounted() {},
};
</script>
"""

SECURITY = """<template><main>
<p>{{ payload }}</p><span :title="payload"></span><div v-html="payload"></div>
</main></template>
<script>
export default {
  props: { payload: { type: String, default: '' } },
  data() { return { trusted: '<b>ok</b>' }; },
};
</script>
"""

COMPONENTS = {
    "Directives.vel": DIRECTIVES,
    "Security.vel": SECURITY,
    "Simple.vel": """<template><main><p>{{ count }}</p><button @click="count++">add</button></main></template>
<script>export default { data() { return { count: 1 }; } };</script>
""",
}

# A component ``<script>`` may import a sibling module, and may declare its own
# ``use:`` actions. Both used to be ignored by the build.
LOCAL_ACTIONS = """export const localFocus = element => {
  element.dataset.localFocus = "local";
  return () => { element.dataset.localFocusCleaned = "1"; };
};
"""

IMPORTS = """<template><main>
<input use:focusPanel="{ select: true }">
<button use:localFocus>local</button>
</main></template>
<script>
import { localFocus } from './actions.js';
export default {
  name: 'Imports',
  data() { return { focused: 0 }; },
  actions: {
    focusPanel(element, params) {
      this.focused += 1;
      element.dataset.focused = String(this.focused);
      element.dataset.params = JSON.stringify(params || {});
      return () => { element.dataset.disposed = '1'; };
    },
  },
};
</script>
"""


@pytest.fixture(scope="module")
def fixture_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("generated-js-fixtures")
    # Generated modules are served to browsers as ESM; Node needs the same hint
    # because the build outputs use the `.js` extension.
    (root / "package.json").write_text('{"type": "module"}\n', encoding="utf-8")
    project = root / "project"
    project.mkdir()
    for name, source in COMPONENTS.items():
        (project / name).write_text(source, encoding="utf-8")
    (project / "Home.vel").write_text(COMPONENTS["Simple.vel"].replace("Simple", "Home"), encoding="utf-8")
    (project / "About.vel").write_text(COMPONENTS["Simple.vel"].replace("Simple", "About"), encoding="utf-8")
    (project / "Imports.vel").write_text(IMPORTS, encoding="utf-8")
    (project / "actions.js").write_text(LOCAL_ACTIONS, encoding="utf-8")

    manifest = {"builds": {}, "examples": []}
    for mode, options in (("dev", {"dev": True}), ("prod", {"mode": "production"})):
        out = root / mode
        result = build_project(str(project), str(out), options=options)
        assert result["failed"] == 0, result
        manifest["builds"][mode] = str(out)

    memory = build_in_memory(str(project), {"mode": "production"})
    memory_dir = root / "memory"
    for name, content in memory.files.items():
        target = memory_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    manifest["builds"]["memory"] = str(memory_dir)

    router_dir = root / "router"
    router_dir.mkdir()
    routes = {
        "/": "home", "/about": "about", "/users/:id": "user",
        "/blog/:slug?": "post", "/docs/*": "docs", "/team-member": "team",
    }
    imports = {name: f"./{name}.js" for name in routes.values()}
    for name in imports:
        (router_dir / f"{name}.js").write_text(
            "export default { mount(target, props) { target.textContent = JSON.stringify(props); "
            "return { unmount() { target.replaceChildren(); } }; } };\n",
            encoding="utf-8",
        )
    for mode in ("hash", "history"):
        generate_router(
            router_dir / f"router-{mode}.js", routes, mode=mode, base="/app/", imports=imports
        )
    manifest["router"] = str(router_dir)

    scripts = root / "scripts"
    scripts.mkdir()
    props = safe_props_json({"text": "</script><!--\u2028", "count": 2})
    (scripts / "hydrate.html").write_text(hydrate_script("/static/App.js", props, nonce="abc123"), encoding="utf-8")
    (scripts / "ppr.html").write_text(ppr_bootstrap_script("/static/App.js", props, nonce="abc123"), encoding="utf-8")
    (scripts / "props.json").write_text(props, encoding="utf-8")

    server_source = (ROOT / "src/teloce/cli/server.py").read_text(encoding="utf-8")
    match = re.search(r"else '<script>(.*?)</script>'", server_source, re.DOTALL)
    assert match, "dev client script not found"
    (scripts / "dev-client.js").write_text(match.group(1), encoding="utf-8")
    dashboard_match = re.search(r"<script>\s*(.*?)\s*</script>", dashboard_module.INDEX_HTML, re.DOTALL)
    assert dashboard_match, "dashboard script not found"
    (scripts / "dashboard.js").write_text(dashboard_match.group(1), encoding="utf-8")
    (scripts / "helpers.js").write_text(
        (GENERATED / "../runtime/compiler-prelude.js").read_text(encoding="utf-8"), encoding="utf-8"
    )
    manifest["scripts"] = str(scripts)

    pwa_project = root / "pwa-project"
    pwa_project.mkdir()
    (pwa_project / "App.vel").write_text(COMPONENTS["Simple.vel"], encoding="utf-8")
    build_project(
        str(pwa_project), str(root / "pwa"),
        options={"plugins": {"pwa": {"name": "Fixture App", "enabled": True}}, "public_path": "/static/"},
    )
    manifest["pwa"] = str(root / "pwa")

    for name in ("basic", "data-story", "small-example", "animations"):
        source = ROOT / "examples" / name
        if not source.is_dir():
            continue
        out = root / f"example-{name}"
        result = build_project(str(source), str(out), options={"minify": True})
        if result["failed"] == 0:
            manifest["examples"].append({"name": name, "dir": str(out)})

    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return root


def test_documented_directives_have_fixtures():
    documented = (ROOT / "docs/directives.md").read_text(encoding="utf-8")
    fixture = DIRECTIVES + SECURITY + COMPONENTS["Simple.vel"] + IMPORTS
    required = {
        "v-if", "v-else-if", "v-else", "<if", "v-for", "<for", "@click", "v-on:click",
        ":class", "v-bind:class", "v-show", ":show", "v-model", ":model", "v-text",
        "v-html", "transition:", "in:", "out:", "animate:flip", "v-virtual-for",
        "v-memo", "v-data-table", "v-scrolly", "v-step", "v-chart-annotation",
        "poll", "live", "use:",
    }
    assert required <= set(re.findall(r"[A-Za-z][\w:-]*", documented)) | {
        token for token in required if token in documented
    }
    missing = sorted(token for token in required if token not in fixture and token not in documented)
    assert not missing, f"documented directives without fixtures: {missing}"


@pytest.mark.parametrize("suite", [
    "components.test.mjs",
    "router.test.mjs",
    "ssr-ppr.test.mjs",
    "dev-dashboard.test.mjs",
    "plugins-sw.test.mjs",
    "helpers-security.test.mjs",
    "examples.test.mjs",
])
def test_generated_javascript(fixture_root, suite):
    node = shutil.which("node")
    if not node or not NODE_MODULES.exists():
        pytest.skip("Run `npm ci` for the Node DOM dependencies")
    env = dict(os.environ, TELOCE_FIXTURE_DIR=str(fixture_root))
    result = subprocess.run(
        # Example shells mount real apps that keep timers alive; exit once the tests finish.
        [node, "--test", "--test-force-exit", str(GENERATED / suite)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-8000:] + result.stderr[-4000:]
