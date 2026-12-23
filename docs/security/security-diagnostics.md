# Security diagnostics (`S1001`–`S1010`)

The compiler analyzes `.vel` templates, component scripts and plain `.html`
documents and emits S-series diagnostics. In normal mode they are warnings and
do not stop a build; in strict mode they become errors. Findings are also
returned in `result["security"]`:

```json
{
  "security": {
    "findings": [{"code": "S1001", "line": 2, "column": 5, "message": "..."}],
    "suppressed": [{"codes": ["S1001"], "reason": "...", "line": 1}],
    "strict": false
  }
}
```

Run `teloce build --security-report --strict-security` in CI; the bundled [`examples/security`](../../examples/security/README.md) app is a clean strict-mode reference. See [Lesson 49](../lessons/49-security-hardening.md) for the workflow.

## Rules

| Code | Meaning | Typical triggers |
|---|---|---|
| `S1001` | Unsafe HTML rendering | `v-html`/`:html` not wrapped in `sanitize()`/`trusted(x, reason)`; dynamic `innerHTML`/`outerHTML`/`insertAdjacentHTML` in scripts or template expressions. |
| `S1002` | Unsafe dynamic URL | Static dangerous `href`/`src`/`action`/`srcset`; dynamic `:href`, `:src`, `:action`, `:formaction`, `:xlink:href`, `:poster`, `:background`, `:cite`, `:srcset` unless wrapped in `safeUrl()`/`safeRedirect()`. |
| `S1003` | Missing safe link attributes | `<a target="_blank">` with an external or dynamic `href` missing `noopener`/`noreferrer`. Teloce auto-adds the missing `rel` tokens during compilation. |
| `S1004` | Dangerous inline event or script pattern | Inline `<script>` in a template/HTML document; inline `on*` attributes; `eval`, `new Function`, `document.write`, wildcard `postMessage(..., "*")` in script or template expressions. |
| `S1005` | Potential client-side secret | Built-in secret patterns or configured custom patterns matched in source; message contains only a redacted value. |
| `S1006` | External resource missing integrity | External `<script src>` or stylesheet/preload `<link href>` without `integrity`. |
| `S1007` | Unsafe redirect construction | Dynamic `location.href = ...`, `location.replace(...)`, `location.assign(...)` (safe relative literals are ignored). |
| `S1008` | Potential prototype pollution | `__proto__`, `prototype`, `constructor` access in template expressions/loops/conditions/events; `Object.setPrototypeOf` in script. |
| `S1009` | Unsafe iframe configuration | Missing `sandbox`; `sandbox` combining `allow-scripts` and `allow-same-origin`; `srcdoc` attribute/binding. |
| `S1010` | Insecure credential storage | `localStorage`/`sessionStorage` writes with credential-like keys (token, auth, session, secret, password, jwt, api key, etc.). |

`SECURITY_CODES` in `teloce.compiler.security` maps codes to descriptions.

## Strict mode

Enable strict mode in project configuration:

```json
{
  "security": {
    "strict": true
  }
}
```

or in `pyproject.toml`:

```toml
[tool.teloce.security]
strict = true
```

or programmatically:

```python
Compiler({"security": {"strict": True}})
Compiler({"security_strict": True})
Builder({"security": {"strict": True}})
```

or with the CLI:

```bash
teloce build --strict-security
```

In strict mode every S-series finding is a `DiagnosticLevel.ERROR`; the
component fails to compile and the build fails. Cached non-strict builds are
invalidated when strict mode is enabled, so a previously successful build
cannot hide findings.

The `--strict-security` CLI flag merges `strict: true` over the project's
security configuration. In the report, strict findings are counted as errors
(`diagnostics.errors`) and a build with findings adds a `<security>` error.

## Development prefix

When `dev` is true (or strict mode is enabled), diagnostic messages are
prefixed with `[Teloce StrictMode] ` to make them stand out in development
output. Release builds (`dev: false`) omit the prefix.

## Suppressions

A suppression must name the diagnostic code and give a reason. Bare
`teloce-ignore` comments are ignored.

```html
<!-- teloce-ignore S1001: reviewed static marketing markup -->
<div v-html="body"></div>
```

```js
// teloce-ignore S1010: non-sensitive UI preference
localStorage.setItem("theme", value);
```

```js
/* teloce-ignore S1002, S1003: partner links are reviewed */
```

- A suppression covers a finding on its own line or the following line.
- Codes are `S####` values separated by commas/spaces, or `*`/`ALL` to cover all
  S codes. Multiple codes in one comment are supported.
- HTML, line (`//`) and block (`/* ... */`) comment forms are recognized.
- Reasons are mandatory and retained in `result["security"]["suppressed"]` and
  in the build report.

Example:

```json
{
  "codes": ["S1001"],
  "reason": "reviewed static marketing markup",
  "line": 2,
  "column": 1,
  "file": "App.vel"
}
```

## `--security-report`

`teloce build --security-report` (or `Builder({"security_report": True})`)
writes:

- `dist/security-report.json`:
  - `files_scanned` — source files analyzed;
  - `diagnostics` — `errors`, `warnings`, `suppressed`, `findings`,
    `suppressed_findings`;
  - `secrets` — status (`clean`/`findings`), redacted findings, suppressions,
    files scanned, limitations;
  - `integrity` — status, algorithm (`sha384`), assets with `integrity` and
    `bytes`;
  - `csp` — status, policy, report_only, verified (`false`), limitations,
    inline hashes, external resources, output path;
  - `headers` — output path, header names and values;
  - `outputs`, `strict`, `generated_at`, `limitations`.
- `dist/_headers` — formatted security headers;
- `dist/security/csp.json` — CSP policy artifact;
- `manifest.json` — SHA-384 `integrity` metadata for emitted JS/CSS.

The CLI prints a summary:

```text
🔐 Security Report:
   Files scanned: 12
   Security diagnostics: Errors: 0, Warnings: 3, Suppressed findings: 1
   Secret scanning: Status: clean (0 findings)
   Asset integrity: Generated (SHA-384, 9 assets)
   Content Security Policy: Generated with 0 reported limitation(s)
   Outputs: security-report.json, _headers, security/csp.json
```

The report scan runs independently of incremental compilation so cached files
are still analyzed. Tests, docs and dependency directories are excluded from
source and secret scanning.

## Automatic fixes and non-changes

- `S1003` adds missing `noopener`/`noreferrer` tokens to external/dynamic
  `_blank` links during compilation. The warning remains so the author knows the
  markup was changed.
- URL attributes in the compiled runtime are guarded at runtime even when a
  template binds them dynamically; the diagnostic encourages explicit
  validation with `safeUrl()`.
- Diagnostics are advisory for application logic. They do not prove the absence
  of vulnerabilities and never replace server-side validation.

## Limitations

- Template analysis is conservative: wrapping a variable that was assigned
  `sanitize(...)` in the script still flags `v-html="variable"` because the
  analyzer does not track data flow across statements. Wrap the binding
  directly (`v-html="sanitize(variable)"`) or suppress with a reason.
- Script analysis uses tree-sitter and pattern matching for common sinks; it is
  not a complete JavaScript taint analysis.
- Secret scanning is pattern-based and only covers known formats.
- `S1003` only covers `<a>`/`<area>` elements; other elements with `target` are
  not given `rel` automatically.
- The HTML document scanner checks static attributes and common elements; it
  does not execute or fully parse complex frameworks embedded in HTML.
