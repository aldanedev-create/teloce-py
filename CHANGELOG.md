## Unreleased

### Added

- Component `v-model` now passes `modelValue` to child components and assigns
  `$event.detail` from `update:modelValue` events. Component names that collide
  with native HTML tags now fail with an actionable diagnostic, and unknown
  `teloce/*` imports fail compilation instead of leaving browser-unresolvable
  imports in generated code.
- Added the packaged `teloce/ui` component library, including accessible form,
  modal, table, alert, and navigation controls with light/dark theme tokens.
  The `ui-login` and `ui-users` Flask examples demonstrate CSRF-protected
  authentication and user CRUD without Node.
- Added the static documentation website under `site/`, with project-site-
  relative hash routing, light/dark themes, published guides and lessons, a
  compiled UI gallery, search, release notes, example pages, and AI-readable
  Markdown indexes. Its workflow builds and validates a Pages-ready artifact;
  GitHub Pages deployment is not enabled.
- Published the user-facing guides, security references, and numbered lessons
  in the static documentation site, with generated navigation, code-copy
  controls, edit links, local Markdown links, and previous/next page navigation.
- Added source-derived `teloce/ui` gallery API pages and compiled per-component
  previews, plus a site checker for published routes, raw Markdown, assets,
  search coverage, and local links.
- **Security hardening toolkit.** `teloce/secure` browser helpers
  (`sanitize`, `trusted`, `safeUrl`, `safeRedirect`, `safeGet`, `safeSet`,
  `postMessage`, `onMessage`, `tokenStore`, escaping helpers) with an allowlist
  sanitizer and entity/control-character/backslash-safe URL validation.
- **Compiler security diagnostics (`S1001`–`S1010`)** for unsafe `v-html`,
  dynamic/static dangerous URLs, missing `rel` on `_blank` links (auto-fixed),
  inline scripts/events and dangerous expression patterns, client-side secrets,
  missing SRI, unsafe redirects, prototype pollution, unsafe iframes and
  credential storage. Strict mode (`security.strict` / `--strict-security`)
  turns findings into errors; suppressions require a code and a reason.
- **Security build report** via `teloce build --security-report`: writes
  `dist/security-report.json`, `dist/_headers`, `dist/security/csp.json` and
  SHA-384 integrity metadata in `manifest.json`; generates CSP from emitted
  inline hashes with limitations and refuses `'unsafe-eval'`.
- **Python security helpers (`teloce.security`)**: `SecurityConfig` loading from
  `teloce.config.json`/`pyproject.toml`, `safe_next_url`, CSRF token
  generation/validation/cookie helpers, `security_headers`,
  `format_headers_file`, `compute_sri`, CSP builders and a redacting
  client-source secret scanner (`scan_text`, `scan_project`).
- **Security guides and audits**: `docs/security.md` expansion,
  `docs/security/*.md`, and `docs/audits/security-audit.md`,
  `architecture-audit.md`, `bug-audit.md`.
- Runtime and compiler regression coverage for the new helpers, diagnostics,
  build report and sanitizer attack payloads (`tests/security/`,
  `tests/runtime/secure.test.mjs`).

- **`main.vel` entry point.** A `main.vel` with no `<template>` or `<script>` is read as a component tree, such as `<StrictMode><Router mode="history"><App /></Router></StrictMode>`, and compiles to `main.js`. A `main.vel` that has either tag is compiled as before.
- **`<StrictMode>` (development only).** Mounts the app, unmounts it and mounts it again, and warns about intervals and `window`/`document` listeners left running, and `computed` properties that return different simple values when run twice. State starts fresh on the second mount. Pages the router mounts after navigation are not double-mounted, and leak checks only see synchronous work.
- `teloce.integrations` with `entry_tags` and `jinja_globals`, which print the tags for a compiled entry from `manifest.json`.
- `html` build option, which writes copies of HTML files pointing at the built entry, and `self_mount`, which makes the entry mount itself.
- The in-memory build serves `main.vel` URLs as the compiled JavaScript.

### Fixed

- `MemoryBuild.asgi_app()` now finds files when mounted under a path prefix, as with Starlette and FastAPI.

### Added


-**- A template expression that ends too early, such as `{{ a + }}`, `{{ user. }}` or `{{ a ? 1 }}`, now fails with `SyntaxError: Unexpected end of expression`. It used to fail with `Cannot read properties of undefined (reading 'value')`, which pointed at nothing in the template. Expressions that were accepted before behave exactly as before.


- **Error overlay for `teloce dev` and `teloce watch`.** Build errors (with code, file and suggested fix) and runtime errors (expressions, event handlers, lifecycle, hydration, PPR, uncaught exceptions, unhandled rejections) now appear on top of the page instead of only in the terminal or console. A failed rebuild no longer reloads the page, so its state is kept; the next good build clears the overlay. Terminal output for failed builds now lists each error instead of only a count. The overlay is dependency-free, rendered in a Shadow DOM and built without `innerHTML`; it is served by the dev server and never added to `teloce build` output. See `docs/debugging.md`.

- CSS imports at the top of a `.vel` file: `import ./card.css` (scoped to the component, the default) and `import global ./reset.css`. Editing an imported CSS file rebuilds the components that import it, and a scoped import over 64 KB warns so large shared CSS can use `import global`.

### Changed

- `teloce dev` now keeps running when the first build fails and hot reload is on, so the error overlay can show the problem and a later save can fix it. It still exits with status 1 under `--no-hmr`, where nothing would rebuild.

### Fixed

- An idle page under `teloce dev` / `teloce watch` reloaded itself about every 15 seconds: the server's keepalive `ping` was handled as a reload signal. The client now ignores it.
- Scope attributes (`data-v-...`) and style ids are derived from the component's project-relative path instead of its name, so two components with the same name in different folders no longer share a scope and bleed scoped CSS into each other.

## 0.4.0

### Added

- Optional in-memory builds: `teloce.build.memory.build_in_memory(root)` builds into a temporary folder, keeps the files in memory and deletes the folder, so no `dist/` is left behind. `MemoryBuild.wsgi_app()` and `.asgi_app()` serve the files (known paths only, MIME types, ETag/304, `nosniff`). Disk stays the default; `teloce build` always writes to disk.
- **Partial Prerendering (PPR).** Mark a top-level region with `<Defer id="…">` and stream it from a Python loader with `Renderer.stream()`. The shell flushes first; boundaries arrive as inert templates and hydrate once with their own props. Builds emit a static shell and boundary list in the manifest. Includes dependency-free ASGI and WSGI adapters (Flask, Django), freshness helpers, a runnable `examples/ppr-streaming/` app and real-browser tests under a strict CSP. `render_stream()` is unchanged. See `docs/ppr-design.md`.

- **WSGI streaming adapter.** `teloce.adapters.wsgi.stream_wsgi()` returns a Flask/Django response body that streams PPR pages without buffering, and `render_all()` is the synchronous wait-for-all mode for crawlers. No new dependency.

- `teloce create` now writes `AGENTS.md`, `CLAUDE.md` and an offline copy of the reference docs (`docs/teloce/`, with a task index and a known-issues list) into every new project. Use `--no-ai-docs` to skip them.
- New `teloce ai-docs` command that adds or refreshes those files in an existing project (`--backend`, `--force`, `--no-docs`).
- `AGENTS.md` and `CLAUDE.md` for contributors to this repository, and `scripts/sync_ai_docs.py` to keep the shipped doc copies in sync.
- Package-style imports in `.vel` scripts: `import { http } from "teloce/runtime"` (also `teloce/network`, `teloce/signals`, `teloce/data`, `teloce/scheduler`, `teloce/table`) is rewritten to the correct relative path for each component. The relative form still works. Unknown `teloce/...` names produce warning `W1002`.

- `teloce typecheck` resolves `teloce/runtime`, `teloce/network`, `teloce/signals`, `teloce/data`, `teloce/scheduler`, `teloce/table` and the relative `teloce-runtime.js` form with the real runtime types. Misuse such as `http.get(42)` is now reported.
- `teloce typecheck` prints the compiler it used (`Checked with tsgo 7.0.2 (pytscheck 0.2.0)`), `--json` adds a `checker` object, and `teloce doctor` reports the type checker.
- Package-style `teloce/...` imports now also work inside plain `.js` and `.ts` modules (hooks, stores, API helpers), not only inside `.vel` scripts. The build rewrites them to the shared runtime for each module's folder depth, including hashed production builds.

### Changed

- README **Getting Started** now uses the `http` network API: the Flask host serves `GET /api/count` and `POST /api/count/increment`, and the component calls them with `http` from `teloce/runtime`. The example is a small counter with a CSS-animated 2D sun (respects `prefers-reduced-motion`) and handles both HTTP errors and transport failures. The Editor Support section now sits after it instead of splitting the install steps.

### Fixed

- A synchronous boundary loader no longer blocks the event loop. A loader doing blocking I/O delayed the shell flush, its own boundary and every other stream on the loop; loaders now run on a worker thread in both the ASGI and WSGI adapters. Async loaders keep running on the loop.
- `v-scrolly` now finds steps that are rendered after the container is bound (`v-for`, `v-if`, async data). It watches for new steps and binds again.
- `teloce typecheck` no longer reports `TS2440` for an explicitly imported signal helper in a TypeScript script, and a bad import is reported once instead of twice (the duplicate at 1:1 is dropped).
- `v-model` on a `<select>` now picks up the current value when its `<option>` elements are rendered later.
- `test_examples_compile_and_build` handles HTML-mode examples such as `flask-youtube-ssr`, which keep components in `ui/*.html`.
- The `github-clone-flask` example test is skipped when Flask-Admin is not installed.

### Known issues

- `in:` / `out:` transitions on a `v-if` element can leave the element on screen in some cases. See `docs/teloce/known-issues.md` in a generated project.

## 0.3.3

### Changed

- The optional `typecheck` extra now requires `pytscheck>=0.2,<0.3`, which bundles the stable TypeScript 7.0.2 native compiler instead of a development preview. `teloce typecheck` behavior and the 61 existing typecheck tests are unchanged.

### Fixed

- Fix the README header so the logo and badges render on GitHub and PyPI: remove escaped HTML tags and nested Markdown links inside attributes, and point the logo at this repository.
- Make the Network API link in the README absolute so it works on PyPI.
- Align `__version_info__` with `__version__`.

## 0.3.2

### Added

- Add framework-agnostic network clients in `teloce/runtime/network.js`: `http` (fetch client with interceptors, retry, timeout and CSRF), `action` (named server calls with caching, invalidation and reactive `resource()`), and `socket` (WebSocket channels with reconnect, queue and heartbeat), plus `createScope()` for component cleanup and a `networkPlugin` for standalone pages.
- Add `teloce.bridge`, a dependency-free Python backend for those clients: `ActionRegistry` (WSGI and ASGI apps), `ChannelHub` (ASGI WebSocket pub/sub) and `Bridge`. It mounts into Flask, FastAPI, Django or any WSGI/ASGI framework without an adapter package. See `docs/network-api.md`.
- Fix the first-party PWA plugin on hosts other than Flaxon: it now links the manifest and theme color itself, defaults the worker scope to the manifest scope, generates placeholder 192/512px icons when none are configured (with a build warning), and explains a rejected registration (`Service-Worker-Allowed`) in `teloce:pwa-error` instead of failing silently.
- Add `teloce.plugins.pwa_server.PwaFiles`, a framework-agnostic WSGI/ASGI app that serves the PWA plugin files with the headers a service worker needs.
- Fix `teloce:pwa-update` firing on the very first install, and make the service worker install even when an optional precached file is missing (only the offline page is required). Development builds can opt in with `plugins.pwa.enabled`.
- Fix the Head plugin ignoring its configured default `title` when the page has no `<title>`.
- Export the network clients from the generated `teloce-runtime.js` barrel.
- Add Lesson 48, a copy-and-paste Flask YouTube library using framework-neutral Teloce SSR.
- Add the `examples/flask-youtube-ssr` application with safe YouTube URL normalization, privacy-enhanced iframes, SSR hydration, and Windows-safe paths.
- Add a Python-only SSR example using the standard-library HTTP server.

### Changed

- Production builds now register extracted CSS files in `manifest.json`, so Flask and other hosts can discover hashed stylesheets reliably.
- The YouTube SSR example uses the native MinifyJS/esbuild bundle path with tree shaking, code splitting, hashing, and a bundle report.

### Security

- SSR iframes are restricted to HTTPS `www.youtube-nocookie.com/embed/...` URLs.

## Parent-to-child prop type checking

### Remaining component-checker integrations

- Check JavaScript/JSDoc SFC scripts, preserve local/wrapped options exports, and resolve named/barrel/alias child contracts through TypeScript.
- Validate registered dynamic component names/props and named/default slot outlets/content.
- Map property diagnostics through actual expression occurrences, HTML attribute entities and UTF-16 source coordinates.

## 3.1: component type-checking contracts

- Model compiled lifecycle hooks, component event names, `$attrs`, data watcher types/context and constructor-union props.
- Type automatically imported signal helpers using the compiler's import decisions without leaking implicit names into ordinary TypeScript.
- Preserve conditional template narrowing across loops and adjacent branches; resolve expression references using lexical AST scopes.
- Add positive and negative compiler-backed regressions. Coverage boundaries remain documented; no universal-support claim is made.

- Validate bindings, static attributes, required props, and unknown names for relative default-imported TypeScript child components; map findings to parent template locations.

## Type checking with pytscheck

- Add `teloce typecheck` and `teloce.typecheck.check_project()` to type-check `<script lang="ts">` blocks, `.ts` files and template expressions (`{{ }}`, `:attr`, `v-if`/`v-else-if`/`v-show`/`v-text`/`v-html`/`v-model`, `v-for` sources and `@event` handlers) with the optional `pytscheck` package.
- Report diagnostics at the original `.html`/`.vel` line and column, with typed `v-for` variables and readable messages.
- Add the `typecheck` extra: `pip install "teloce-py[typecheck]"`.

## Optional first-party plugins

- Add opt-in Forms, internationalization, accessibility, Head/SEO and PWA modules.
- Emit enabled modules and plugin descriptors in the build manifest.
- Generate an explicit static-asset service worker and offline fallback; keep API data uncached.
- Include plugin runtime files in wheels and document Flaxon configuration and cleanup.

## Directive contracts and lifecycle fixes

- Add detailed JSDoc for built-in directive families, custom hooks and actions.
- Preserve custom resource receivers, row scopes and modifier changes.
- Update function-valued directives and remove obsolete event listeners and visibility state.
- Dispose standalone directive resources and listeners when replacing nodes.
- Guard disposed scrolly callbacks and honor zero virtual-list overscan.

## Async component lifecycle fixes

- Allow explicit remounts to retry failed lazy imports.
- Stop the previous component and clear its host when remounting.
- Preserve shared pending loads and reject stale mounts after cleanup.

## Runtime JSDoc coverage

- Check every maintained runtime JavaScript module with strict, no-emit TypeScript.
- Document shared option contracts and intentional dynamic boundaries.
- Resolve the ambiguous combined-runtime `batch` export to the signal API.

# Changelog

### Runtime type checks

- Add JSDoc contracts and strict, no-emit JavaScript checking for signals, scheduling, effects/computed exports and lifecycle helpers. Add pinned development tooling and a CI check; runtime stays JavaScript.

All notable changes to Teloce-Py are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

Release dates below are the first upload dates on [PyPI](https://pypi.org/project/teloce-py/#history), in UTC. Historical summaries were reconstructed from repository changes up to each publication date. The repository has no release tags; comparison links use commits instead. Teloce-Py remains beta software.

## [3.0]

### Fixed
- Harden compiled component remounting, lazy-load ownership/retries, polling/live cleanup and visibility scheduling.
- Report cleanup failures without abandoning remaining resources; register HMR records only on mount and run `beforeMount` before rendering.
- Block mixed-case dangerous forwarded URLs, inline handler/srcdoc attributes, and dangerous SVG `xlink:href` values in rendered HTML.
- Make callable signals expose a reactive `.value` accessor so component model bindings and SSR state seeding notify subscribers correctly.
- Synchronize native `v-model` controls after state changes on direct, structural and fallback paths, using live loop scope for initial values and edits.
- Preserve normalized `.trim`/`.number` text and focused `.lazy` edits, respect IME composition, synchronize checkbox arrays/radios/selects, and clean up composition handlers.

### Added
- Type checking inherits project tsconfig settings, real-file imports, and installed declarations through PyTSCheck project context; object-style props infer supported constructor types.
- Independent AST-based SSR programs, safe public snapshots, named slots, explicit hydration and runtime diagnostics.
- Manifest-selected SSR entries, bounded render caching and the `teloce prerender` command.
- Node expression parity and Chromium hydration regression coverage.

### Changed
- `ssr: true` now produces `.ssr.json` programs; use `ssr: "legacy"` for Jinax artifacts.
- Preserve computed member expressions, `undefined`, numeric exponents, loop index aliases and original template locations in the canonical AST.


### Changed
- Initialize keyed-row dependency caches during the first render and attach their DOM references during the existing binding walk, avoiding a second collection/setup pass. Single-root edits in unchanged row order skip whole-list reconciliation.
- Direct DOM updates now default to enabled, with automatic compatibility fallbacks and an explicit disable switch.
- Production builds default to native MinifyJS bundling, optimizing the resolved module graph once; `--no-bundle` preserves separate modules.
- Keyed reconciliation minimizes moves using a longest increasing subsequence; simple keyed rows cache dependency snapshots and skip unchanged rendering.
- Virtual lists preserve overlapping rows and cancel queued scroll work on cleanup.


### Added
- First-class MinifyJS production minifier and bundler, installed as a Python dependency.
- Native split bundles, hashed outputs, original `.vel` source map composition, metadata, and build reporting.
- Adapter and bundler APIs, backend configuration, production browser regression tests, and Node esbuild parity checks.
- Opt-in direct DOM updates for supported bindings, with compatibility reconciliation and strict diagnostics for unsupported expressions.
- Tree-sitter syntax analysis for JavaScript/JSX and TypeScript/TSX, with a legacy parser fallback.
- Imported TypeScript module handling and incremental build coverage.
- Configurable HTML component support across compilation, builds, development, and watch workflows.
- Component scaffolding CLI command.
- Data utilities and runtime features for CSV, data tables, virtual lists, memoization, URL state, polling, live data, and actions.
- Local component auto-registration, `$attrs` forwarding, static child rendering, and embed output.
- Data-story example and lessons covering components, data workflows, performance, actions, and static exports.

### Changed
- Expanded production configuration, JavaScript/TypeScript tooling guidance, and troubleshooting documentation.
- Extended compiler optimization, source mapping, scoped CSS handling, and SSR support.

### Changed
- Build stages share one source snapshot; Tree-sitter parsers and bounded source/tree analysis are reused per thread.
- Development builds reuse import analysis, invalidate transitive component/TypeScript dependencies, and avoid rewriting unchanged generated files.
- Optional persistent development workers receive fresh source text and close through the Builder context manager.
- Direct updates index bindings by dependency, generate simple reader functions, and reconcile supported conditional/list regions independently.

### Fixed
- Reactive arrays notify length, truncated-index, and iteration dependencies correctly.
- Scheduler failures no longer discard unrelated queued jobs; unsubscribing cancels pending callbacks and subscriptions receive current values.
- Empty direct text bindings create real text nodes; keyed updates preserve focus/selection and read current global state in row events.
- Modular keyed-list helpers clean up removed/unmounted rows and avoid detaching unchanged rows.
- Authored import/export and lazy-import paths now resolve hashed copied assets.
- `jobs=0` correctly selects the automatic worker count instead of matching `False`.
- Builder CSS manifest syntax and optional Flaxon SSR tests are compatible with Python 3.10.

## [0.2.5] - 2026-09-13

### Added
- Shared compiled runtime and a Python router facade.
- Production minifier, build reports, and expanded asset/build configuration.
- CLI diagnostics and additional component, runtime, router, and browser regression coverage.
- GitHub-style Flask application example.
- Lessons on transitions and animations, signals in `.vel`, SPA development, and an image-studio application.

### Changed
- Expanded component import handling, project scanning, and production build optimization.
- Improved generated component updates, runtime DOM handling, and reactive signal integration.
- Expanded router and runtime documentation.

### Fixed
- Compiler, generated runtime, and component import edge cases covered by new regression tests.
- Updated configuration-driven Flask and Django admin examples and their build integration.

## [0.2.4] - 2026-09-01

### Added
- Configuration-driven Flask example and Django admin dashboard example.
- Reusable demo UI components and application shell example.
- TypeScript-in-`.vel`, lazy-loading, shared-runtime, and project configuration lessons.
- Additional plugin, router, scoped CSS, SFC, and documented-example regression coverage.

### Changed
- Hardened script parsing, component generation, scoped CSS, and SFC parsing.
- Improved plugin registry/hooks, router generation, lint fixes, and build configuration.
- Expanded API documentation and the directive cheatsheet.

### Fixed
- Compiler and runtime edge cases found during hardening.
- Corrected examples and documentation for TypeScript, component imports, and project layouts.

## [0.2.3] - 2026-08-29

### Added
- JavaScript syntax parser and script-analysis tooling.
- Optional esbuild build adapter.
- Jinax/Jinja-compatible SSR helpers that render server-safe templates without executing component JavaScript.
- CLI and configuration options for expanded build workflows.
- Compiler stress tests and regression tests for expression security, component imports, CSS, SSR, and runtime behavior.
- Flaxon cheatsheet and gallery examples.
- Production architecture, security, compatibility, testing, and deployment guidance.

### Changed
- Hardened compiler generation, template lexing, script/SFC parsing, and scoped CSS processing.
- Improved component and standalone runtime behavior, router generation, and development tooling.
- Expanded manifests and production builder capabilities.

## [0.2.0b2] - 2026-08-27

### Added
- Production build pipeline with asset copying, bundling, manifests, and output writing.
- Single-file compile command and expanded lint tooling.
- Flaxon project scaffold and generated `teloce.config.json`.
- Signals/reactivity lessons, runtime/router guidance, debugging lessons, and framework integration examples.
- Flaxon standalone runtime notebook example.

### Changed
- Improved project creation for basic, Flask, Django, FastAPI, and Flaxon templates.
- Added project-name and template validation and corrected generated requirements.
- Expanded development server, watch, build, and CLI workflows.
- Kept Teloce Studio and Flaxon OS outside the compiler repository.

### Fixed
- Preserved loop scope in dynamic bindings.
- Corrected runnable README examples and framework integrations.
- Protected runtime notebook interpolation from Jinax processing.
- Improved compiler, lint, development-server, and browser behavior with regression coverage.

### Notes
- This version is published on PyPI, but there is no corresponding version-file bump or release tag in the repository. Its summary covers repository changes through the publication time.

## [0.2.0b1] - 2026-08-24

### Changed
- Prepared the beta PyPI package metadata and changed the package version from `0.1.0` to `0.2.0b1`.

## [0.1.0] - 2026-08-24

### Added
- Initial alpha release of the Python-native Teloce compiler and runtime.
- `.vel` single-file component parsing and JavaScript generation.
- Template interpolation, event handling, two-way binding, conditions, and loops.
- Component resolution, scoped CSS, and source map support.
- Development server, watch/build workflows, debugging, and project creation CLI.
- Python web framework integration examples for Flask, Flaxon, Django, and FastAPI.
- Error diagnostics, documentation, examples, and an initial test suite.

[Unreleased]: https://github.com/aldanedev-create/teloce-py/compare/7728cab89e5dfaeaef8c782f7e614d77ad775597...main
[0.2.5]: https://github.com/aldanedev-create/teloce-py/compare/67edb0d5c94d9f32a7deb62c4e98920d566996d2...7728cab89e5dfaeaef8c782f7e614d77ad775597
[0.2.4]: https://github.com/aldanedev-create/teloce-py/compare/ab5667d353d670551d4f5c4f001156b8ddfce94c...67edb0d5c94d9f32a7deb62c4e98920d566996d2
[0.2.3]: https://github.com/aldanedev-create/teloce-py/compare/dd34cea...ab5667d353d670551d4f5c4f001156b8ddfce94c
[0.2.0b2]: https://github.com/aldanedev-create/teloce-py/compare/28caaf4fc03ea3407d011e6a8ca2a645219835e5...dd34cea
[0.2.0b1]: https://github.com/aldanedev-create/teloce-py/compare/859a016fef3042973285647f1b438e5b9c543582...28caaf4fc03ea3407d011e6a8ca2a645219835e5
[0.1.0]: https://github.com/aldanedev-create/teloce-py/commit/859a016fef3042973285647f1b438e5b9c543582
