# Teloce-Py

**Documentation:** [Browse the Teloce-Py website](https://aldanedev-create.github.io/teloce-py/)

<p align="center">
  <img src="https://raw.githubusercontent.com/aldanedev-create/teloce-py/main/assets/py-teloce.jpg" alt="Teloce-Py logo" width="160">
</p>

<p align="center">
  Build interactive Python apps with <code>.vel</code> components. No Node.js required.
</p>

<p align="center">
  <a href="https://pypi.org/project/teloce-py/"><img src="https://img.shields.io/pypi/v/teloce-py" alt="PyPI version"></a>
  <a href="https://github.com/aldanedev-create/teloce-py/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
  <a href="https://aldanedev-create.github.io/teloce-py/"><img src="https://img.shields.io/badge/docs-website-4f46e5" alt="Documentation website"></a>
  <a href="https://github.com/aldanedev-create/teloce-py/blob/main/docs/README.md"><img src="https://img.shields.io/badge/docs-read-green" alt="Documentation"></a>
</p>

Teloce-Py is a UI compiler for Python web applications. It compiles `.vel` single-file components into browser JavaScript, scoped CSS, and server-rendering instructions. The compiler takes care of the UI; your Python framework (Flask, FastAPI, Django, or Flaxon) keeps handling routes, APIs, databases, auth, and security.

<p align="center">
  <img src="https://raw.githubusercontent.com/aldanedev-create/teloce-py/main/assets/demo.gif" alt="A Teloce-Py counter app: clicking the button increments a count stored on the Flask server, next to an animated sun" width="420">
</p>

<p align="center">
  <em>The <a href="#getting-started">Getting Started</a> app: one <code>.vel</code> component and a Flask backend.</em>
</p>

## Features

- **UI compiler:** Compile `.vel` components into optimized browser assets and server-rendering instructions.
- **Single-file components:** Template, script, and scoped style in one `.vel` file.
- **Bring your own backend:** Works with Flask, FastAPI, Django, and Flaxon.
- **No Node.js:** Production builds use [MinifyJS](https://github.com/aldanedev-create/teloce-py/blob/main/docs/minifyjs.md), a native esbuild engine bundled in the wheel.
- **Fast builds:** Tree shaking, mangling, code splitting, source maps, and hashed assets.
- **Server-side rendering (SSR):** Render component output on the Python server, then hydrate it in the browser.
- **Partial Prerendering (PPR):** Send an HTML shell first and stream deferred regions as their Python loaders finish.
- **Hydration:** Turn server-rendered component output into interactive browser UI.
- **Security hardening:** `S1001`–`S1010` compiler diagnostics with strict mode, `teloce/secure` browser helpers (allowlist sanitizer, URL/redirect validation), `teloce.security` server helpers (CSRF, safe redirects, headers, CSP/SRI), a redacting secret scanner, and `teloce build --security-report`. See the [security guide](docs/security.md).

## Feature demos

<p align="center">
  <img src="https://raw.githubusercontent.com/aldanedev-create/teloce-py/main/assets/security.gif" alt="Teloce security demo: sanitized HTML preview, rejected javascript: URL, and a CSRF-protected note saved to Flask" width="640">
</p>
<p align="center">
  <em><a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples/security">Security hardening</a> — strict diagnostics, <code>sanitize()</code>, <code>safeUrl()</code>, CSRF-protected writes, CSP and safe redirects.</em>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/aldanedev-create/teloce-py/main/assets/data-story.gif" alt="Teloce data story demo: chart bars, virtual list scrolling, and live filtering of a sortable table" width="640">
</p>
<p align="center">
  <em><a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples/data-story">Data story</a> — CSV loading, chart annotations, <code>v-virtual-for</code>, URL-synced state and a filterable table.</em>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/aldanedev-create/teloce-py/main/assets/fastapi-cms.gif" alt="Teloce FastAPI CMS demo: select a page, edit its title and body, and save through a typed Python API" width="640">
</p>
<p align="center">
  <em><a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples/fastapi-cms">FastAPI CMS</a> — reactive forms and state compiled from <code>.vel</code>, backed by a Python API.</em>
</p>

## Teloce Ecosystem

Teloce is designed to support both Python-based application development and JavaScript-based workflows.

### Teloce-Py

[Teloce-Py](https://github.com/aldanedev-create/teloce-py) is the Python implementation. It lets developers build applications using `.vel` single-file components without requiring Node.js.

It is a UI compiler, not a Python web framework. It handles component compilation, scoped styles, browser assets, production builds, SSR, hydration, and PPR while your Python framework remains in control of the application.

The server renderer uses a validated render program rather than executing component JavaScript in Python. For PPR, `<Defer>` boundaries let the host flush the page shell and stream independently loaded regions.

### Teloce-NPM

[Teloce-NPM](https://github.com/aldanedev-create/teloce-npm) is the companion npm project for the Teloce ecosystem.

It provides npm-based tooling and packages for developers working with Teloce and JavaScript-based projects. It complements Teloce-Py by supporting workflows outside the Python package environment.

**Explore Teloce-NPM:**

- [Teloce-NPM repository](https://github.com/aldanedev-create/teloce-npm)
- [Three.js example](https://github.com/aldanedev-create/teloce-npm/tree/main/examples/three-example)

The [Three.js example](https://github.com/aldanedev-create/teloce-npm/tree/main/examples/three-example) demonstrates using Teloce-NPM in a project with Three.js.

Together, Teloce-Py and Teloce-NPM provide different ways to work with the Teloce ecosystem.

## Getting Started

This walkthrough builds a small counter with an animated 2D sun. The count lives on the Flask server, and the
component reads and updates it through Teloce's built-in [`http` network API](https://github.com/aldanedev-create/teloce-py/blob/main/docs/network-api.md).
The same component works with any backend that returns JSON.

Install:

```bash
python -m pip install teloce-py Flask
```

Create `static/js/App.vel`:

```html
<script>
import { http } from "teloce/runtime";

export default {
  data() { return { count: 0, busy: false, error: "" }; },
  mounted() { this.load(); },
  methods: {
    async request(send) {
      this.busy = true;
      try {
        const res = await send();
        if (res.ok) { this.count = res.data.count; this.error = ""; }
        else this.error = "Request failed (" + res.status + ")";
      } catch (e) {
        this.error = "Server unreachable";
      }
      this.busy = false;
    },
    load() { return this.request(() => http.get("/api/count")); },
    increment() { return this.request(() => http.post("/api/count/increment")); }
  }
};
</script>

<template>
  <main class="scene">
    <div class="sun" aria-hidden="true">
      <div class="rays"></div>
      <div class="core"></div>
    </div>
    <button @click="increment" :disabled="busy">Clicked {{ count }} times</button>
    <p class="error" v-if="error">{{ error }}</p>
  </main>
</template>

<style scoped>
.scene { display: grid; justify-items: center; gap: 1.5rem; padding: 2rem; font-family: system-ui, sans-serif; }
.sun { position: relative; width: 120px; height: 120px; }
.core { position: absolute; inset: 24px; border-radius: 50%; background: #ffc83d; box-shadow: 0 0 24px #ffb300; animation: pulse 3s ease-in-out infinite; }
.rays { position: absolute; inset: 0; border-radius: 50%; background: repeating-conic-gradient(#ffb300 0 8deg, transparent 8deg 30deg); mask: radial-gradient(circle closest-side, transparent 62%, #000 64%); animation: spin 14s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes pulse { 50% { transform: scale(1.08); } }
@media (prefers-reduced-motion: reduce) { .core, .rays { animation: none; } }
.error { color: #b42318; }
</style>
```

Create `app.py`:

```python
from pathlib import Path
from flask import Flask, jsonify, render_template
from teloce.build import build_project

ROOT = Path(__file__).parent
build_project(ROOT, out_dir=ROOT / "dist", options={"dev": True})

app = Flask(__name__, static_folder="dist/static", static_url_path="/static")
count = 0

@app.get("/")
def home():
    return render_template("app.html")

@app.get("/api/count")
def get_count():
    return jsonify(count=count)

@app.post("/api/count/increment")
def increment():
    global count
    count += 1
    return jsonify(count=count)

if __name__ == "__main__":
    app.run(debug=True)
```

Create `templates/app.html`:

```html
<!doctype html>
<html>
  <body>
    <div id="app"></div>
    <script type="module">
      import { mount } from "{{ url_for('static', filename='js/App.js') }}";
      mount("#app");
    </script>
  </body>
</html>
```

Run it and open [http://127.0.0.1:5000](http://127.0.0.1:5000):

```bash
python app.py
```

Click the button: each click sends `POST /api/count/increment`, and reloading the page keeps the count because it
is stored on the server.

### How the `http` API works

- `import { http } from "teloce/runtime"` gives you a fetch client. The build rewrites that import to the right
  path for each component.
- `http.get(url)` and `http.post(url, body)` return `{ data, status, ok }`. A non-2xx status **resolves**, so check
  `res.ok`. Only transport failures (timeout, offline, abort) throw a `NetworkError`, which is why the example wraps the
  call in `try`/`catch`.
- JSON bodies are encoded for you, requests use `credentials: "same-origin"`, and the default timeout is 10 seconds.
  Retries, interceptors and CSRF-token support are opt-in via `http.setConfig(...)`.
- The counter is an in-memory demo: it is shared by every visitor and resets when the server restarts. For a real
  app, store it in a database and protect writes with your framework's CSRF checks.

Teloce also ships `action` (named server calls) and `socket` (WebSocket channels). See the
[Network API guide](https://github.com/aldanedev-create/teloce-py/blob/main/docs/network-api.md).


## Routing

Add components under `static/js/pages` and the build generates `router.js`:

| File | Route |
|---|---|
| `pages/Home.vel` | `/` |
| `pages/About.vel` | `/about` |
| `pages/users/[id].vel` | `/users/:id` |

## App entry: `main.vel`

`static/js/main.vel` describes how your app starts:

```html
<StrictMode>
  <Router mode="history">
    <App />
  </Router>
</StrictMode>
```

`App.vel` needs an outlet for the pages. Add `data-teloce-link` to links the router should handle:

```html
<template>
  <nav>
    <a href="/" data-teloce-link>Home</a>
    <a href="/about" data-teloce-link>About</a>
  </nav>
  <div id="router-view"></div>
</template>

<script>
export default {};
</script>
```

Mount the compiled entry from your HTML:

```html
<div id="app"></div>
<script type="module">
  import { mount } from "/static/js/main.js";
  mount("#app");
</script>
```

In history mode, your server must return this HTML for every page route. Leave out `mode="history"` to use hash URLs, which need no server fallback.

For an app without pages, leave out `<Router>`.

### StrictMode

In development, `<StrictMode>` mounts your app, unmounts it and mounts it again. It warns about:

- intervals that are still running after unmount
- `window` and `document` listeners that were not removed
- `computed` properties that return different simple values when run twice

State starts fresh on the second mount. Pages opened by navigating inside the app are mounted once, and leak checks only see synchronous work. Production builds mount once.

## CSS imports

Put imports at the top of a `.vel` file, outside `<script>`:

```html
import ./card.css
import global ./reset.css
```

The first is scoped to the component. The second applies to the whole page.

## Editor Support

Optional but recommended: install the [Teloce extension for VS Code](https://marketplace.visualstudio.com/items?itemName=Flaxon-vscode.teloce-vscode). It adds syntax highlighting, diagnostics, autocomplete, hover information, formatting, and snippets for `.vel` files.

```bash
code --install-extension Flaxon-vscode.teloce-vscode
```

Or open the Extensions panel (`Ctrl+Shift+X` / `Cmd+Shift+X`), search for **Teloce**, and click **Install**. Teloce-Py works without it.

## Project Structure

```text
my-app/
├── app.py
├── teloce.config.json
├── static/
│   └── js/
│       └── App.vel       # Your source
├── templates/
│   └── app.html          # HTML shell with #app mount
└── dist/                 # Generated, never edit by hand
```

## Production Build

```bash
teloce lint --strict
teloce build --source-map --hash-assets --bundle --report --security-report --strict-security
```

Teloce strips common TypeScript syntax during compilation. The optional `teloce typecheck` command checks scripts and supported template expressions with PyTSCheck.

## Documentation

- [Documentation](https://github.com/aldanedev-create/teloce-py/blob/main/docs/README.md)
- [SSR and hydration](https://github.com/aldanedev-create/teloce-py/blob/main/docs/ssr-and-hydration.md)
- [PPR design and implementation](https://github.com/aldanedev-create/teloce-py/blob/main/docs/ppr-design.md)
- [Network API: http, action, socket](https://github.com/aldanedev-create/teloce-py/blob/main/docs/network-api.md)
- [Security guide](https://github.com/aldanedev-create/teloce-py/blob/main/docs/security.md) and [Lesson 49: security hardening](https://github.com/aldanedev-create/teloce-py/blob/main/docs/lessons/49-security-hardening.md)
- [Project structure](https://github.com/aldanedev-create/teloce-py/blob/main/docs/lessons/file-structure.md)
- [Examples](https://github.com/aldanedev-create/teloce-py/blob/main/examples/README.md):
  - [Flask chat](examples/flask-chat)
  - [FastAPI CMS](https://github.com/aldanedev-create/teloce-py/tree/main/examples/fastapi-cms)
  - [Django Admin](examples/django-admin-vel)
  - [Django scanner](https://github.com/aldanedev-create/teloce-py/tree/main/examples/django-scanner)
  - [Flaxon network](https://github.com/aldanedev-create/teloce-py/tree/main/examples/flaxon-network)
  - [Gallery](https://github.com/aldanedev-create/teloce-py/tree/main/examples/teloce-gallery)

## Status

Teloce-Py is in beta. Pin your version and test generated assets on your target framework and platform.

## License

[MIT](https://github.com/aldanedev-create/teloce-py/blob/main/LICENSE)

## Runtime Contributor Checks

The JavaScript runtime uses JSDoc types with a development-only checker:

```bash
npm ci --ignore-scripts
npm run typecheck
```

See [coverage and workflow](https://github.com/aldanedev-create/teloce-py/blob/main/docs/runtime-typechecking.md).

Runtime files stay `.js`; Python application users do not need Node or TypeScript.

## Optional Component Type Checking

On Python 3.11+, install:

```bash
pip install "teloce-py[typecheck]"
```

Then run:

```bash
teloce typecheck ui
```

Or use JSON output for CI:

```bash
teloce typecheck ui --json
```

This checks TypeScript script blocks, `.ts` files/declarations, and supported template expressions using the bundled PyTSCheck compiler.

See the [type-checking guide](https://github.com/aldanedev-create/teloce-py/blob/main/docs/typecheck.md) for API examples, diagnostic locations, optional dependency handling, and prototype limits.

Plain JavaScript components are skipped. Project tsconfig settings and dependency declarations are inherited automatically; object-style props infer supported constructor types. Props passed to statically imported TypeScript children are validated. Array-style prop values, dynamic children, and some import forms remain limited.

You can also explore this [Teloce-NPM Three.js example](https://github.com/aldanedev-create/teloce-npm/tree/main/examples/three-example).
