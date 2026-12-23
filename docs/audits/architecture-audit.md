# Architecture audit

Scope: compiler, runtime, build pipeline and configuration loading on
`feat/security-hardening` (baseline `5c7a49f`). This audit records how the
security work fits into the existing architecture, the gaps found and the
decisions taken.

## System map

```text
.vel / .html source
        │
        ▼
SFCParser (sfc/parser.py) ──► Component(template AST, script, styles)
        │
        ▼
Compiler._compile (compiler/compiler.py)
  ├─ SecurityAnalyzer (compiler/security.py)  ──► S1001–S1010 + suppressions
  ├─ apply_security_transformations (rel on _blank links)
  ├─ Transformer ──► Optimizer ──► Generator (compiler/generator.py)
  │        ├─ shared runtime: import __teloceCreateCompiledComponent
  │        └─ inline runtime: SAFE_EXPRESSION_RUNTIME + DOM runtime + inline secure helpers
  └─ result {code, css, map, diagnostics, ast, component, direct_plan, security, success}
        │
        ▼
Builder.build (build/builder.py)
  ├─ copies shared runtime + runtime modules (scheduler, signals, data, table, network, secure)
  ├─ compiles components (parallel workers or sequential, incremental cache)
  ├─ bundles/minifies, copies assets, writes HTML entrypoint, plugins
  ├─ writes manifest.json
  └─ if --security-report:
        generate_security_report (security/report.py)
          ├─ analyze_source over project sources
          ├─ scan_project secrets
          ├─ SHA-384 integrity for emitted JS/CSS
          ├─ generate_csp_artifact ──► dist/security/csp.json
          ├─ security_headers + format_headers_file ──► dist/_headers
          └─ dist/security-report.json + manifest integrity metadata
```

Runtime modules are ESM; the standalone runtime is a CDN-style IIFE with its
own inlined evaluator/sanitizer. Generated component modules either import the
shared runtime barrel (which imports `./secure.js`) or embed an inline runtime
that cannot use ESM imports.

## Findings and changes

### ARCH-01 — Compiler results had no structured security metadata

- **Evidence:** `Compiler._compile` returned `{code, css, map, diagnostics, ast,
  component, direct_plan, success}`; security diagnostics had no dedicated
  channel and callers could not distinguish security findings from feature
  warnings.
- **Change:** `_compile` now runs `SecurityAnalyzer` after SFC parsing and
  before transformation, converts findings to `Diagnostic`s with codes
  `S####`/levels/suggestions/notes, applies `apply_security_transformations`,
  and returns `result["security"] = {findings, suppressed, strict}` (also in
  `_empty_result`).
- **Risk/limitation:** analyzer failure is caught and treated as no findings so
  a security-analysis bug cannot break compilation; this is a deliberate
  availability trade-off. `tests/security/test_security_compiler.py` covers the
  contract.

### ARCH-02 — Parallel build workers dropped compiler diagnostics

- **Evidence:** `_compile_one` in `builder.py` returned only `output`, `size`
  and `source_hash`; `_compile_file` returned `result` but the parent loop
  discarded it. Security findings from compiled files could not be aggregated
  across workers.
- **Change:** `_compile_file` includes `security` in its returned dict;
  `_compile_one` forwards it over IPC; the parent loop appends file-tagged
  findings/suppressions to `results["security"]`. The manifest generator still
  picks only its known fields, so manifest shape is unchanged.
- **Risk/limitation:** cache hits do not replay findings into
  `results["security"]`; the `--security-report` scan runs `analyze_source`
  independently over all source files so cached builds are still reported.

### ARCH-03 — Project security configuration was not loaded or forwarded

- **Evidence:** `ProjectConfiguration` defaults had no `security` section;
  `Builder` created `Compiler(self.options)` in `__init__` before the project
  root was known; `_compile_file` created per-file compilers without a security
  config.
- **Change:** Added `src/teloce/security/config.py` (`SecurityConfig`,
  `load_security_config` reading `teloce.config.json` `"security"` and
  `pyproject.toml` `[tool.teloce.security]`, with overrides winning), loaded it
  in `Builder.build()` after resolving the root, and passed
  `compiler_options["security"] = self.security_config` in `_compile_file`.
  The CLI merges `--strict-security` over the project config and passes
  `security_report`.
- **Risk/limitation:** `teloce.config.json` takes precedence over
  `pyproject.toml` when both define overlapping keys (documented in
  `docs/security/security-diagnostics.md`). `Builder.__init__` still creates an
  unused `self.compiler` with pre-root options; it is not used for component
  compilation (existing behavior retained to avoid API changes).

### ARCH-04 — Strict mode could reuse non-strict incremental output

- **Evidence:** `changed_inputs` only considered source hashes; a component
  compiled successfully without strict mode would be a cache hit after
  enabling `security.strict`, bypassing strict errors.
- **Change:** When `self.security_config.strict` is true, `changed_inputs` is
  extended with all source hashes and cache keys, forcing recompilation and
  strict diagnostics. `test_strict_mode_does_not_reuse_non_strict_cache`
  covers this.
- **Risk/limitation:** strict builds lose incremental cache benefits; this is
  intentional for safety.

### ARCH-05 — Sanitizer logic duplicated across three runtime paths

- **Evidence:** `compiled.js` (shared runtime), `standalone.js` (IIFE) and
  `generator.py` inline runtime each had separate sanitizer/URL logic; the
  standalone and inline variants diverged (missing URL attributes, different
  scheme handling).
- **Change:** Shared runtime now imports `sanitize`/`safeUrl`/`isTrustedHtml`
  from `src/teloce/runtime/secure.js`. `builder.py` copies `secure.js` beside
  the shared runtime and `runtime_imports.py` maps `teloce/secure` to it.
  Standalone (IIFE, no ESM imports) and inline generator runtime embed mirrored
  allowlist implementations because they cannot import modules.
- **Risk/limitation:** Mirrored implementations can drift. All three are
  exercised by runtime/generated tests; any future sanitizer change must update
  `secure.js`, `standalone.js` and `_INLINE_SECURE_RUNTIME_JS` together. The
  public `teloce/secure` API is not added to the `runtime.js` barrel to keep the
  existing runtime export snapshot stable.

### ARCH-06 — Build report scanning independent of compiler cache

- **Evidence:** Builder outputs are cached; report needs complete project
  coverage including cached files, `.js`/`.ts` modules and templates.
- **Change:** `src/teloce/security/report.py` walks project source files
  (excluding out dir, tests/docs/benchmarks/dependencies), calls
  `analyze_source`, runs `scan_project` with `exclude_paths=[out]`, hashes
  emitted JS/CSS, generates CSP and headers, and writes `security-report.json`.
  Strict report findings add a `<security>` error and fail the build if it had
  not already failed.
- **Risk/limitation:** Report analysis duplicates compile-time analysis for
  fresh builds (acceptable overhead; report is opt-in). `.html` documents are
  analyzed by a lightweight `HTMLParser` scanner because `SFCParser` expects
  `<template>` sections.

### ARCH-07 — Integrity/CSP generation ordering

- **Evidence:** Hashes must cover final minified/bundled/hashed outputs;
  manifest is written near the end of `build()`.
- **Change:** Report generation runs after `manifest.json` is written and after
  bundling/minification/entrypoint generation. Integrity metadata is applied to
  the in-memory manifest and `manifest.json` is rewritten. CSP scanning reads
  final HTML/JS in `dist/`.
- **Risk/limitation:** If a host rewrites asset URLs after build (for example
  changing base paths), CSP origins and SRI values must be regenerated against
  the final files. SRI is metadata only; templates must opt in to
  `integrity="..."` attributes.

### ARCH-08 — Browser runtime guard and typecheck integration for `secure`

- **Evidence:** `typecheck/adapter.py` generated virtual declarations for
  `runtime`, `network`, `signals`, `data`, `scheduler`, `table`; `secure` was
  missing. Runtime tests import `compiled.js` directly.
- **Change:** Added `secure.d.ts` export to the virtual runtime declarations and
  `"secure": "secure.js"` to `RUNTIME_MODULES`; `Builder` copies `secure.js`.
  Updated `tests/test_typecheck_runtime_imports.py` expected set and the
  compiled-runtime audit harness to write `secure.js` + `package.json` beside
  `compiled.mjs`.
- **Risk/limitation:** Type declarations for `secure` are generated from the
  runtime barrel (`export * from "teloce/secure"`), so consumers get typed
  helpers. The existing `tests/types/runtime-contracts.js:60` unused
  `@ts-expect-error` is a pre-existing baseline typecheck issue (reproduced on
  HEAD in an isolated checkout), unrelated to this work.

### ARCH-09 — Secret scanner scope and false positives

- **Evidence:** Initial `scan_project` walked all text files including `tests/`
  and `docs/`, which contain intentional fake credentials.
- **Change:** `_IGNORED_DIRS` excludes `tests`, `test`, `__tests__`, `docs`,
  `benchmarks` plus generated/dependency dirs; `exclude_paths` lets the builder
  exclude the configured output directory. Documented limitations in
  `docs/security/secret-scanning.md`.
- **Risk/limitation:** Secrets in ignored directories are not scanned; users
  can scan them explicitly by copying files or extending the scanner. This is a
  trade-off to keep the build report actionable.

### ARCH-10 — Embed postMessage origin

- **Evidence:** `builder._write_dev_entrypoint` emitted
  `parent.postMessage({type:"teloce:embed-resize",...},"*")`.
- **Change:** The script computes `targetOrigin` from `document.referrer`
  origin, falling back to `location.origin`, and passes it explicitly.
- **Risk/limitation:** Cross-origin embeds that suppress the referrer will not
  receive resize messages; this is a safe degradation (no data leak). Hosts
  needing resize with `referrerpolicy="no-referrer"` should size the iframe
  themselves or configure a reviewed embed script.

## Configuration and CLI surface

- New config section `security` in `teloce.config.json` and
  `[tool.teloce.security]` in `pyproject.toml`.
- New CLI flags: `teloce build --security-report`, `teloce build
  --strict-security`.
- New result keys: `Compiler.compile()["security"]`,
  `Builder.build()["security"]`, `Builder.build()["security_report"]`,
  `Builder.build()["security_report_path"]`, `Builder.build()["integrity"]`.
- New output artifacts only when `--security-report` is enabled:
  `dist/security-report.json`, `dist/_headers`, `dist/security/csp.json`, plus
  manifest `integrity` metadata.

## Recommended follow-ups

1. Add a nonce-aware server helper that generates a per-response CSP and
   injects matching nonces into the document helpers automatically.
2. Consider a shared generated source for the sanitizer constants to eliminate
   drift between `secure.js`, `standalone.js` and the inline generator runtime.
3. Add provenance tracking for `sanitize()` variables in templates to reduce
   `S1001` false positives.
4. Add server-side HTML sanitization helper guidance/examples (Bleach/nh3) for
   SSR rich text.
5. Run generated suites in CI with `npm ci` (the compiled runtime audit suite
   is skipped without `jsdom`).
