# Bug audit

This audit lists defects found during the security-hardening work, with
location, reproduction, severity, correction and regression test. Baseline is
commit `5c7a49f083ff4a2ab56fa3a4531c1067249a80a4`.

## Security bugs fixed

### BUG-01 — Sanitizer deny-list left active elements (High)

- **Location:** `src/teloce/runtime/compiled.js` (`sanitizeHtml`),
  `src/teloce/runtime/standalone.js` (`sanitizeHtml`),
  `src/teloce/compiler/generator.py` (inline sanitizer).
- **Description:** Only `script,iframe,object,embed,link,meta,base` (compiled)
  or a similar list (standalone/inline) were removed. `<style>`, `<form>`,
  `<input>`, `<button>`, `<select>`, `<template>`, SVG animation elements,
  `<foreignObject>`, `<use>` and `<math>` survived; attributes were not
  allowlisted, so `style` and unknown attributes passed through.
- **Reproduction (pre-fix):** sanitize
  `<style>body{background:url(https://evil.example)}</style><form action="https://evil.example"><input name="password"></form>`
  returned both elements. Run `node --test tests/runtime/secure.test.mjs` for
  the corrected assertions.
- **Severity:** High.
- **Correction:** Replaced with allowlist sanitizers in `secure.js`,
  `standalone.js` and the inline runtime constant; dangerous tags removed,
  unknown tags unwrapped, attributes allowlisted, comments removed.
- **Regression tests:** `tests/runtime/secure.test.mjs` sanitizer tests,
  `tests/runtime/compiled.test.mjs`, `tests/runtime/standalone.test.mjs`.

### BUG-02 — URL validation bypasses in runtime sanitizers (High)

- **Location:** `compiled.js` `isDangerousUrl`; `standalone.js`
  `sanitizeHtml`; `generator.py` inline `__isDangerousUrl`.
- **Description:** Protocol-relative URLs (`//evil.example`) passed; HTML
  entity-encoded schemes were not decoded; control characters beyond
  tab/newline/NUL (e.g. `\u000b`) could hide schemes; the standalone attribute
  URL list omitted `xlink:href`, `poster`, `background`, `cite`, `data`.
- **Reproduction (pre-fix):** `isDangerousUrl('//evil.example/x')` → `false`;
  entity-encoded `javascript:` not decoded in JS URL checks.
- **Severity:** High.
- **Correction:** Shared `safeUrl` policy with two-pass entity decoding
  (including `&amp;`), control-character and backslash rejection,
  protocol-relative rejection by default, origin comparison, `srcset`
  validation; extended URL attribute lists in compiled runtime and sanitizer.
- **Regression tests:** `tests/runtime/secure.test.mjs` ("safeUrl rejects...",
  "safeUrl options...", "sanitize blocks encoded URL schemes...").

### BUG-03 — `safeUrl` accepted absolute URLs containing backslashes (Medium)

- **Location:** `src/teloce/runtime/secure.js` (`safeUrl`).
- **Description:** Backslash rejection was in the relative-URL branch only;
  `https://example.com\@evil.example/` was accepted.
- **Reproduction:** `safeUrl('https://example.com\\@evil.example/')` returned
  the value instead of `""` before the fix.
- **Severity:** Medium.
- **Correction:** Reject `\` globally before scheme handling.
- **Regression tests:** `tests/runtime/secure.test.mjs` rejection matrix.

### BUG-04 — Entity decoding missed `&amp;` wrapping (Medium)

- **Location:** `secure.js` `decodeSchemeEntities`,
  `compiler/security.py` `_decode_basic`, `security/urls.py`
  `_decode_entities`.
- **Description:** `&amp;#106;avascript:` decoded to `&#106;avascript:` after
  one pass and was not decoded again; Python used a single `html.unescape`
  after regex replacement.
- **Reproduction:** `safe_next_url('&amp;#106;avascript:alert(1)')` and
  `safeUrl('&amp;#106;avascript:alert(1)')` should return fallback/empty.
- **Severity:** Medium.
- **Correction:** Added `amp` entity mapping and two-pass decoding; Python
  applies `html.unescape` inside the loop.
- **Regression tests:** `tests/runtime/secure.test.mjs`,
  `tests/security/test_security_helpers.py::TestSafeNextUrl`.

### BUG-05 — `allowStyle` was ignored by `sanitize` (Medium)

- **Location:** `src/teloce/runtime/secure.js` (`cleanAttributes`).
- **Description:** The attribute allowlist check ran before the `style` branch,
  and `style` is not in the default allowlist, so even
  `sanitize(html, { allowStyle: true })` removed all `style` attributes.
- **Reproduction:** `sanitize('<p style="color: red">ok</p>', { allowStyle: true })`
  returned `<p>ok</p>`; the test in `tests/runtime/secure.test.mjs` failed
  before the fix.
- **Severity:** Medium (documented option was non-functional).
- **Correction:** Allow `style` when `options.allowStyle` is true, then apply
  the CSS denylist (`url(`, `expression(`, `@import`, `javascript:`,
  `vbscript:`, `behavior:`).
- **Regression test:** `tests/runtime/secure.test.mjs` ("sanitize supports a
  style allowlist for reviewed CSS").

### BUG-06 — CSP nonce value was missing its closing quote (Medium)

- **Location:** `src/teloce/security/csp.py` (`build_csp_policy`).
- **Description:** The generated directive token was `'nonce-<token>` instead
  of `'nonce-<token>'`, producing malformed CSP source expressions.
- **Reproduction:** `build_csp_policy(nonce="abc")["directives"]["script-src"]`
  contained `'nonce-abc`; asserted in
  `tests/security/test_security_helpers.py::TestCspAndIntegrity::test_build_policy_defaults_and_hashes`.
- **Severity:** Medium (browser would reject or misinterpret the nonce source).
- **Correction:** Emit `'nonce-<token>'` and record the supplied nonce in the
  artifact.
- **Regression test:** `test_build_policy_defaults_and_hashes`.

### BUG-07 — `'unsafe-eval'` refusal bypassed via `csp.extra_directives` (Medium)

- **Location:** `src/teloce/security/csp.py` (`build_csp_policy`).
- **Description:** `csp_extra_directives` values were stored as a single list
  item (e.g. `["'self' 'unsafe-eval'"]`), and the guard compared each item to
  the literal `"'unsafe-eval'"`, so combined strings passed.
- **Reproduction:** `build_csp_policy({"csp": {"extra_directives": {"script-src": "'self' 'unsafe-eval'"}}})`
  did not raise before the fix.
- **Severity:** Medium.
- **Correction:** Tokenize directive values and reject `'unsafe-eval'` in any
  token.
- **Regression test:**
  `tests/security/test_security_helpers.py::TestCspAndIntegrity::test_build_policy_rejects_unsafe_eval_and_bad_nonce`.

### BUG-08 — Builder ignored `security` from project configuration (Medium)

- **Location:** `src/teloce/build/builder.py` (`build`, `_compile_file`).
- **Description:** `Builder` loaded no security config and did not pass one to
  per-file `Compiler` instances, so `"security": {"strict": true}` in
  `teloce.config.json`/`pyproject.toml` had no effect on compilation.
- **Reproduction:** build a project with `v-html` and
  `teloce.config.json` `{"security": {"strict": true}}`; baseline build
  succeeded. Test `test_strict_mode_from_project_config` now fails the build.
- **Severity:** Medium (false sense of enforcement).
- **Correction:** Load `SecurityConfig` in `build()` and set
  `compiler_options["security"] = self.security_config` in `_compile_file`.
- **Regression test:**
  `tests/security/test_security_build.py::TestStrictSecurityBuild::test_strict_mode_from_project_config`.

### BUG-09 — Strict mode could reuse non-strict cached build (Medium)

- **Location:** `src/teloce/build/builder.py` (`build`, `changed_inputs`).
- **Description:** Enabling `security.strict` after a successful non-strict
  build reused cached component outputs, so strict errors were never evaluated.
- **Reproduction:** build unsafe component non-strict, then rebuild with
  `security={"strict": True}` on the same output directory; baseline reused
  cache and succeeded.
- **Severity:** Medium.
- **Correction:** Invalidate all cache entries when `security_config.strict` is
  true.
- **Regression test:**
  `tests/security/test_security_build.py::TestStrictSecurityBuild::test_strict_mode_does_not_reuse_non_strict_cache`.

### BUG-10 — Template expressions were not checked for dangerous calls (Medium)

- **Location:** `src/teloce/compiler/security.py` (`SecurityAnalyzer._walk_template`).
- **Description:** Only prototype member access was checked for events; event
  expressions such as `@click="eval(x)"`, `localStorage.setItem("token", x)`,
  `location.href = next`, `postMessage(msg, "*")` and `el.innerHTML = x` were
  not diagnosed.
- **Reproduction:** compile `<button @click="eval(value)">`; baseline emitted no
  security diagnostic. `test_event_expression_patterns` now asserts `S1004`,
  `S1010`, `S1007`, `S1001`.
- **Severity:** Medium.
- **Correction:** Added `_check_expression` for bindings and event handlers.
- **Regression test:**
  `tests/security/test_security_compiler.py::TestScriptAndExpressionDiagnostics::test_event_expression_patterns`.

### BUG-11 — Plain HTML documents were not analyzed (Medium)

- **Location:** `src/teloce/compiler/security.py` (`analyze_source`).
- **Description:** `SFCParser` requires a `<template>` section; for plain
  `.html` documents (such as `templates/index.html`), `parse()` returned `None`
  and `analyze_source` fell back to script analysis, missing inline handlers,
  dangerous URLs, external scripts without SRI, iframe issues, etc.
- **Reproduction:** `analyze_source('<!doctype html><html><body><button onclick="alert(1)">x</button></body></html>', 'templates/index.html')`
  returned no findings before the fix.
- **Severity:** Medium.
- **Correction:** Added `_HtmlSecurityScanner` + `_analyze_html_document` using
  `HTMLParser` for static HTML analysis and secret scanning.
- **Regression test:**
  `tests/security/test_security_compiler.py::TestAnalyzeSource::test_html_file_uses_template_analysis`.

### BUG-12 — CSRF cookie parsing failed for multiple cookies (Low)

- **Location:** `src/teloce/security/csrf.py` (`_cookie_mapping`).
- **Description:** Cookie strings were parsed with `parse_qsl`, which splits on
  `&`; a `Cookie` header like `"theme=dark; csrftoken=abc; other=1"` produced
  the wrong value/name.
- **Reproduction:** `extract_csrf_token({}, "theme=dark; csrftoken=abc; other=1")`
  returned `None` before the fix.
- **Severity:** Low (helper correctness; server frameworks usually pass a
  mapping).
- **Correction:** Split cookie strings on `;` and `=` manually.
- **Regression test:**
  `tests/security/test_security_helpers.py::TestCsrf::test_extract_prefers_header_then_form_then_cookie`.

### BUG-13 — Secret scanner flagged test and documentation fixtures (Low)

- **Location:** `src/teloce/security/secrets.py` (`_IGNORED_DIRS`,
  `_candidate_files`).
- **Description:** The scanner walked `tests/` and `docs/`, where fake
  credentials are intentionally used in regression tests/docs, producing noisy
  findings in project reports. It also lacked a way to exclude a custom output
  directory.
- **Reproduction:** `scan_project(tmp_path)` with a fake key in `tests/` and
  `src/` reported both before the fix.
- **Severity:** Low.
- **Correction:** Ignore `tests`, `test`, `__tests__`, `docs`, `benchmarks` and
  accept `exclude_paths` (builder excludes the configured out dir).
- **Regression test:**
  `tests/security/test_security_helpers.py::TestSecretScanner::test_scan_project_skips_tests_and_ignored_directories`.

### BUG-14 — Embed script used wildcard `postMessage` target (Low/Medium)

- **Location:** `src/teloce/build/builder.py` (`_write_dev_entrypoint`).
- **Description:** Embed resize events were posted with `"*"` as target origin.
- **Reproduction:** build with `embed={"enabled": True}` and inspect
  `dist/index.html`; it contained `postMessage(...,"*")`.
- **Severity:** Low/Medium.
- **Correction:** Derive the target origin from `document.referrer` (fallback
  `location.origin`) and pass it explicitly.
- **Regression test:**
  `tests/security/test_security_build.py::TestStrictSecurityBuild::test_embed_script_uses_explicit_postmessage_origin`.

### BUG-15 — `sanitizeHtml` fallback returned first child's `outerHTML` (Low)

- **Location:** `src/teloce/runtime/compiled.js` (`sanitizeHtml`).
- **Description:** `node.innerHTML || node.content?.firstChild?.outerHTML || ""`
  could return only the first child's markup when `innerHTML` was empty,
  dropping content or returning an unexpected fragment.
- **Reproduction:** pre-fix sanitizer output depended on this fallback for
  edge-case fragments; replaced by direct `template.innerHTML` from the
  allowlist sanitizer.
- **Severity:** Low.
- **Correction:** Return sanitizer serialization directly.
- **Regression tests:** `tests/runtime/compiled.test.mjs`,
  `tests/generated/components.test.mjs`.

### BUG-16 — Project security report omitted excluded output directory (Low)

- **Location:** `src/teloce/security/report.py` (initial implementation during
  this work).
- **Description:** Secret scanning could re-scan emitted files when the output
  directory was custom and not in the default ignore list.
- **Correction:** `generate_security_report` passes `exclude_paths=[out]` to
  `scan_project`, and `_iter_source_files` skips the resolved output directory.
- **Regression tests:** build report tests use a `dist/` inside the project and
  assert clean scanning; `scan_project` test covers exclusions.

## Verified pre-existing fixes (not regressed)

The hardening notes recorded earlier bug fixes; these were spot-checked and
remain covered by existing tests:

- `__component.hydrate = hydrate;` semicolon in `generator.py` (release
  minification validity) — `tests/generated/components.test.mjs`.
- `v-virtual-for` empty `min-height` expression — `compiled.js` lines ~906-929;
  runtime tests.
- String prop defaults — runtime/component tests.
- Safe evaluator builtins with null prototype — expression security tests.
- Release builds `dev` flag default — build tests.
- Local script module copy — `tests/generated/components.test.mjs`.
- Component-declared `actions` merging — `tests/generated/components.test.mjs`.
- Production minification — generated/build tests.

## Known baseline issue (not fixed here)

`npm run typecheck` reports one error on an isolated checkout of baseline
`5c7a49f`:

```text
tests/types/runtime-contracts.js(60,1): error TS2578: Unused '@ts-expect-error' directive.
```

It is unrelated to the security changes (reproduced in
`/tmp/teloce-base` from `git archive HEAD`); the new `secure.js` JSDoc passes
`tsc`. This audit does not weaken the existing type contract test; fixing the
component return-type inference is a separate typing cleanup.
