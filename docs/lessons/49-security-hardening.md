# Lesson 49: security hardening from build to browser

Security is split across three layers: the Python server, the build pipeline,
and the browser component. Teloce's security toolkit reduces common mistakes in
each layer, but it does not replace authentication, authorization, or a secure
deployment. This lesson wires the pieces together; the runnable companion is
[`examples/security`](../../examples/security/README.md).

## 1. Turn on strict diagnostics and the security report

Add a `security` section to `teloce.config.json`:

```json
{
  "security": {
    "strict": true,
    "secrets": { "scan": true },
    "csp": { "enabled": true },
    "headers": { "hsts": false }
  }
}
```

Then build with the report enabled:

```bash
teloce build --out-dir dist --security-report --strict-security
```

`--strict-security` turns S-series findings (`S1001`–`S1010`) into build errors.
`--security-report` writes:

- `dist/security-report.json` — diagnostics, redacted secret findings, SRI
  metadata, CSP details and limitations;
- `dist/_headers` — recommended security headers for static hosts;
- `dist/security/csp.json` — the generated policy and inline hashes;
- SHA-384 `integrity` entries in `dist/manifest.json`.

Findings are also returned programmatically:

```python
from teloce.build import build_project

result = build_project(".", options={"security_report": True})
print(result["security"]["findings"])
print(result["security_report"]["diagnostics"])
```

`Builder` and `Compiler` also accept `security={"strict": True}` directly.
`pyproject.toml` supports the same settings under `[tool.teloce.security]`.

## 2. Fix HTML and URL findings with `teloce/secure`

The browser module ships beside the shared runtime. Import it by package name:

```vel
<script>
import { sanitize, safeUrl, safeRedirect } from "teloce/secure";

export default {
  data() { return { html: "", next: "/" }; },
  methods: {
    // Template expressions see component state and methods, not module imports.
    // Keep the helper names so S1001/S1002 recognize the sanitized bindings.
    sanitize(value) { return sanitize(value); },
    safeUrl(value) { return safeUrl(value); },
    safeRedirect(value) { return safeRedirect(value); },
  },
};
</script>

<template>
  <div v-html="sanitize(html)"></div>
  <a :href="safeUrl(next)">Continue</a>
  <a :href="safeRedirect(next)">Back</a>
</template>
```

- `v-html` must use `sanitize(value)` or `trusted(value, "reason")`; the
  allowlist sanitizer strips scripts, styles, forms, frames, event handlers and
  dangerous URLs. See [Sanitization](../security/sanitization.md).
- Dynamic `:href`, `:src`, `:action`, `:poster` and related bindings should be
  wrapped in `safeUrl()`/`safeRedirect()`. The compiled runtime also blocks
  dangerous values, but the diagnostic keeps the contract explicit. See
  [URL security](../security/url-security.md).
- `_blank` links need `rel="noopener noreferrer"`; Teloce adds missing tokens
  during compilation and keeps the `S1003` warning so you know the markup
  changed.
- Iframes need a `sandbox` attribute; avoid combining `allow-scripts` with
  `allow-same-origin` unless the embedded origin is trusted and reviewed.

The standalone CDN runtime has its own inlined sanitizer and keeps
`allowRawHtml: false` by default. Do not set it to `true` for untrusted input.

## 3. Protect mutations with CSRF helpers

Generate a token on the server and expose it to the page:

```python
from flask import Flask, abort, jsonify, render_template, request, session
from teloce.security import SAFE_METHODS, csrf_token, validate_csrf

app = Flask(__name__)
app.secret_key = "load-from-environment"

@app.before_request
def ensure_token():
    if "csrf_token" not in session:
        session["csrf_token"] = csrf_token()

@app.before_request
def protect_mutations():
    if request.method in SAFE_METHODS:
        return None
    if not validate_csrf(
        request.method,
        expected=session.get("csrf_token"),
        headers=request.headers,
        form=request.form,
        cookies=request.cookies,
    ):
        abort(403)
    return None

@app.context_processor
def inject_token():
    return {"csrf_token": session.get("csrf_token", "")}

@app.get("/")
def home():
    return render_template("index.html")
```

Put the token in the HTML shell and configure the browser client:

```html
<meta name="csrf-token" content="{{ csrf_token }}">
```

```js
import { createHttp } from "teloce/runtime";

const api = createHttp({
  csrf: {
    enabled: true,
    token: () => document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "",
  },
});

await api.post("/api/notes", { title, body });
```

`HttpClient` attaches the token only to unsafe methods and only to same-origin
or configured `baseURL` targets. `validate_csrf()` accepts the header, a form
field, or a double-submit cookie; prefer the synchronizer pattern for sensitive
actions. See [CSRF protection](../security/csrf.md).

## 4. Validate redirects on both sides

Never pass a raw `?next=` value to `redirect()`:

```python
from flask import redirect, request
from teloce.security import safe_next_url

@app.get("/go")
def go():
    return redirect(
        safe_next_url(
            request.args.get("next"),
            default="/",
            base_url=request.host_url,
        )
    )
```

In the browser, use `safeRedirect()` before assigning `location` or building a
navigation link. Both helpers reject `javascript:`, `data:`, protocol-relative
URLs, backslashes, control characters and encoded slash tricks; absolute URLs
are allowed only for the same origin or an explicit allowlist. The browser
check is not authorization: enforce access control on the server.

## 5. Apply headers and a CSP that matches the build

`security_headers()` returns `X-Content-Type-Options`, `Referrer-Policy`,
`Permissions-Policy`, and a CSP. When the build already produced
`dist/security/csp.json`, reuse its policy so inline script/style hashes match:

```python
import json
from pathlib import Path
from teloce.security import load_security_config, security_headers

CSP_PATH = Path("dist/security/csp.json")
policy = json.loads(CSP_PATH.read_text())["policy"] if CSP_PATH.is_file() else None
headers = security_headers(load_security_config("."), csp=policy)

@app.after_request
def add_headers(response):
    for name, value in headers.items():
        response.headers.setdefault(name, value)
    return response
```

- The generated policy refuses `'unsafe-eval'`, hashes inline scripts/styles,
  and records limitations with `verified: false`. Test it in a real browser
  before enforcing it.
- HSTS is off by default; enable `headers.hsts` only on HTTPS deployments.
- SRI values are in `manifest.json` when the report runs; add
  `integrity="..."` and `crossorigin="anonymous"` only where CORS allows it.
  See [Content Security Policy](../security/content-security-policy.md) and
  [Subresource Integrity](../security/subresource-integrity.md).

## 6. Keep secrets out of the browser

The secret scanner checks `.vel`, `.html`, `.js` and `.ts` sources against
built-in and configured patterns and redacts values in reports. Tests, docs,
`node_modules`, build output and dependency directories are skipped. Add custom
patterns or suppressions in configuration:

```json
{
  "security": {
    "secrets": {
      "patterns": [
        { "name": "internal-token", "pattern": "tok_[A-Za-z0-9]{24}", "severity": "high" }
      ],
      "suppressions": [
        { "pattern": "example-token", "reason": "documentation fixture" }
      ]
    }
  }
}
```

Never put real credentials in `.vel` files, `localStorage`, generated
JavaScript or public source maps. Browser-delivered values are public. See
[Secret scanning](../security/secret-scanning.md).

## 7. Suppressions are auditable exceptions

Every suppression needs a code and a reason; a bare `teloce-ignore` is ignored.

```html
<!-- teloce-ignore S1004: reviewed inline module bootstrap; the build hashes this script for the generated CSP -->
<script type="module">import { mount } from "/static/js/App.js"; mount("#app");</script>
```

```js
// teloce-ignore S1010: non-sensitive UI preference
localStorage.setItem("theme", value);
```

Used suppressions are recorded in `result["security"]["suppressed"]` and in the
build report. Prefer fixing the finding; suppress only when the reason is
reviewable.

Server-rendered templates have one extra constraint: the SSR expression subset
does not allow arbitrary function calls, so `safeUrl(video.embed_url)` cannot
run during SSR. Validate the URL on the server and suppress the template
finding with a reason, as the YouTube example does:

```html
<!-- teloce-ignore S1002: embed_url is server-validated to https://www.youtube-nocookie.com/embed/<video-id> -->
<iframe :src="video.embed_url" sandbox="allow-scripts allow-same-origin" ...></iframe>
```

## 8. Test the security boundary

Add tests for the pieces that a compiler test cannot prove:

```python
def test_csrf_is_required(client):
    assert client.post("/api/notes", json={"title": "x"}).status_code == 403

def test_external_redirect_falls_back(client):
    response = client.get("/go?next=https://evil.example/phish")
    assert response.headers["Location"] == "/"
```

Useful commands while iterating:

```bash
teloce lint --strict
teloce build --security-report --strict-security
python -m pytest tests/security -q
node --test tests/runtime/secure.test.mjs
```

The repository's own coverage lives in `tests/security/`,
`tests/runtime/secure.test.mjs` and `tests/generated/helpers-security.test.mjs`.
The security example adds an end-to-end check that builds with strict mode and
exercises CSRF, headers and redirects through Flask's test client.

## Checklist

- [ ] `security.strict` is enabled in configuration or CI runs `--strict-security`.
- [ ] `teloce build --security-report` is clean (or every suppression has a reason).
- [ ] Every `v-html` uses `sanitize()` or an audited `trusted()` reason.
- [ ] Dynamic URLs use `safeUrl()`/`safeRedirect()`; redirects use `safe_next_url()`.
- [ ] Mutating requests validate CSRF tokens on the server.
- [ ] Responses include security headers and a tested CSP; HTTPS enables HSTS.
- [ ] Secrets are server-side only; the report's secret scan is clean.
- [ ] Authentication, authorization, rate limits and upload limits are tested at
      the API boundary.

## Related guides

- [Security guide](../security.md)
- [Threat model](../security/threat-model.md)
- [Security diagnostics](../security/security-diagnostics.md)
- [Framework integration](../security/framework-integration.md)
- [Secure browser API](../security/secure-api.md)
- [Security audit](../audits/security-audit.md)
