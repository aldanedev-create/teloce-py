# Content Security Policy

Teloce can generate a strict-by-default Content Security Policy (CSP) and a
`_headers` file during a build. The generated policy is a reviewed starting
point, not a verified deployment: the build cannot run a browser and the
report marks `verified: false`.

## Enabling and configuring

Security settings live in `teloce.config.json` under `"security"` or in
`pyproject.toml` under `[tool.teloce.security]`.

```json
{
  "security": {
    "csp": {
      "enabled": true,
      "report_only": false,
      "script_src": ["'self'"],
      "style_src": ["'self'"],
      "img_src": ["'self'", "data:"],
      "connect_src": ["'self'"],
      "font_src": ["'self'"],
      "media_src": ["'self'"],
      "frame_src": ["'self'"],
      "extra_origins": ["https://cdn.example.com"],
      "extra_directives": {
        "upgrade-insecure-requests": ""
      }
    }
  }
}
```

Build with:

```bash
teloce build --security-report
```

This writes `dist/security/csp.json` and `dist/_headers` (unless
`csp.enabled` is false, in which case `_headers` still contains the other
security headers and the CSP section of the report is `disabled`).

## Generated policy

Default directives:

```text
default-src 'self';
script-src 'self';
style-src 'self';
img-src 'self' data:;
connect-src 'self';
font-src 'self';
media-src 'self';
frame-src 'self';
object-src 'none';
base-uri 'self';
frame-ancestors 'none';
form-action 'self'
```

The build scans emitted HTML for inline `<script>`/`<style>` blocks and hashes
them (`'sha256-...'`), and scans emitted `.js` modules for embedded component
CSS (`__style = "..."`) to add matching style hashes. External scripts and
styles are recorded; if their origin is not in the corresponding directive, a
`CSP_EXTERNAL_SCRIPT_ORIGIN` or `CSP_EXTERNAL_STYLE_ORIGIN` limitation is added
to the report and `csp.json` so you can add the origin to `extra_origins` if it
is expected.

## Nonces

`build_csp_policy(config, nonce="...")` adds `'nonce-...'` to `script-src` and
`style-src`. The nonce is validated: empty values or values containing
whitespace, quotes, angle brackets, `&` or line breaks raise `ValueError`. The
artifact records `nonce_supported: true` and the supplied nonce. A build-time
static nonce is not useful for every response; for per-response nonces, call
`build_csp_policy()` or `security_headers()` in the server request handler and
pass the nonce into the HTML template. `teloce.server.document` supports nonce
placeholders for server-rendered documents.

## Refusals and safety checks

- `'unsafe-eval'` is rejected in any directive, including through
  `csp.extra_directives` (a `ValueError` is raised).
- `report_only: true` emits `Content-Security-Policy-Report-Only` instead of
  the blocking header.
- The policy can still include `'unsafe-inline'` if configuration explicitly
  requests it; the report adds `CSP_UNSAFE_INLINE_CONFIGURED`.

## Limitations reported by the build

`collect_csp_inputs()` and `generate_csp_artifact()` report:

| Code | Meaning |
|---|---|
| `CSP_INLINE_EVENT_HANDLERS` | Inline `on*` attributes cannot be hashed; move them to Teloce `@event` handlers. Marked `blocking`. |
| `CSP_JAVASCRIPT_URL` | `javascript:`/`vbscript:`/`data:text/html` URLs in emitted HTML; blocked by CSP and unsafe. Marked `blocking`. |
| `CSP_INLINE_STYLE_ATTRIBUTES` | Inline `style` attributes need `'unsafe-inline'` for `style-src-attr` or should move to stylesheets. |
| `CSP_META_REFRESH` | `<meta http-equiv="refresh">` is not controlled by CSP. |
| `CSP_EXTERNAL_SCRIPT_ORIGIN` / `CSP_EXTERNAL_STYLE_ORIGIN` | External resources from origins not in the policy. |
| `CSP_UNSAFE_INLINE_CONFIGURED` | Configuration explicitly allows `'unsafe-inline'`. |

`csp.blocking` is `true` when inline handlers or dangerous URLs were found.

## Deployment notes

- The `_headers` file uses Netlify/Cloudflare syntax (`/*` then indented
  `Name: value` lines). Other hosts (Nginx, Vercel, Flask/FastAPI middleware)
  must emit the same headers themselves; use `security_headers()` in Python.
- HSTS is only included when `security.headers.hsts` is true (or `hsts=True` is
  passed to `security_headers()`). Only enable it for HTTPS deployments.
- The generated CSP may block:
  - third-party analytics/font/script origins not listed in `extra_origins`;
  - inline event handler attributes (which Teloce templates should avoid);
  - dynamic `new Function`/`eval` (the Teloce runtime does not need them);
  - inline styles injected by third-party libraries;
  - `blob:`/`worker-src` content if you use workers or blob URLs.
- Start with `report_only: true` in production, review browser reports, then
  switch to blocking mode.
- `csp.json` and `security-report.json` contain hashes and policy details but
  no secrets; still treat build artifacts as internal if they reveal
  infrastructure URLs.

## Python helpers

```python
from teloce.security import build_csp_policy, generate_csp_artifact, security_headers

artifact = generate_csp_artifact("dist", config)
policy = build_csp_policy(config, nonce="per-request-nonce", script_hashes=["'sha256-...'"])
headers = security_headers(config, csp=policy["policy"], hsts=True)
```

## Tests

- `tests/security/test_security_helpers.py::TestCspAndIntegrity`
- `tests/security/test_security_build.py::TestSecurityReportBuild`
