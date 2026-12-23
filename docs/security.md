# Security guide

Teloce is a UI compiler, not a security boundary. Treat every browser value
as untrusted and enforce security in Python and at the deployment edge. Teloce
provides compiler diagnostics, browser helpers, server-side request helpers,
CSP/SRI/header generation and a secret scanner to reduce common mistakes, but
none of them replaces authentication, authorization or a secure deployment.

## Required rules

- Validate and authorize every API request on the server.
- Use CSRF protection for cookie-authenticated state changes. Teloce's browser
  client can send tokens (`csrf` on `HttpClient`), and the Python helpers in
  `teloce.security.csrf` generate and validate them on the server.
- Configure restrictive CORS; never use `*` with credentials.
- Keep secrets, database URLs, and deployment tokens out of `.vel`, IndexedDB,
  generated JavaScript, and public source maps. Browser-delivered values are
  public; use `teloce build --security-report` to catch accidental credentials.
- Escape server values in Jinax/Jinja templates.
- Prefer normal text interpolation over `v-html`.
- Sanitize HTML before using `v-html`, even when it came from an API. Wrap the
  value with `sanitize()` or mark reviewed HTML with `trusted(html, reason)` from
  `teloce/secure`.
- Validate redirect targets with `safeRedirect()` in the browser and
  `safe_next_url()` on the server. Never pass a raw `?next=` value to a redirect.
- Validate dynamic URLs with `safeUrl()` and prefer `tokenStore` or HttpOnly,
  Secure, SameSite cookies over `localStorage` for credentials.
- Set a Content Security Policy appropriate for your CDN and asset strategy.
  Teloce can generate a strict default policy and `_headers` file, but review
  and test it in a real browser before blocking production traffic.
- Limit uploads by size, type, filename, and storage location.
- Rate-limit search, crawler, and expensive API endpoints.

The generated expression runtime rejects dangerous property paths and does not
use `eval()` or `Function()`. This reduces accidental code execution, but it
does not make untrusted application code safe. Do not run user-provided Python
or JavaScript in the server process; use an isolated sandbox or a separate
execution service with resource limits.

Debug dashboards, HMR endpoints, detailed source maps, crawler controls, and
development error traces must be disabled or protected in public deployments.
Client routing does not protect an admin page. The Python route and every data
endpoint must authenticate and authorize independently.

## Browser helpers: `teloce/secure`

```vel
<script setup>
import { sanitize, safeUrl, safeRedirect, tokenStore } from "teloce/secure";

const cleanHtml = sanitize(apiHtml);
const docsUrl = safeUrl(userUrl);
const next = safeRedirect(query.next, { fallback: "/" });
tokenStore.set("access", shortLivedToken);
</script>
```

Available helpers:

| Helper | Purpose |
|---|---|
| `escapeHtml`, `escapeAttribute` | Escape text for HTML text and quoted attribute contexts. |
| `sanitize(html, options?)` | Allowlist-based HTML sanitizer for untrusted markup. |
| `trusted(html, reason)` / `isTrustedHtml(value)` | Explicit, audited opt-out for reviewed markup. |
| `safeUrl(value, options?)` | Validate `href`/`src`/`action` values against dangerous schemes. |
| `safeRedirect(value, options?)` | Keep same-origin paths or explicitly allowed origins. |
| `safeGet`, `safeSet` | Own-property reads/writes that reject prototype keys. |
| `postMessage`, `onMessage` | Require explicit target origins and allowed origin filters. |
| `tokenStore` | In-memory token storage; lost on reload and still reachable by XSS. |

See [Secure browser API](security/secure-api.md) and
[Sanitization](security/sanitization.md) for the full contract and limits.

## Compiler diagnostics and strict mode

The compiler emits S-series security diagnostics (`S1001`–`S1010`) for unsafe
HTML, dynamic URLs, missing `rel`, inline script/event patterns, client-side
secrets, missing SRI, unsafe redirects, prototype pollution, unsafe iframes and
credential storage. Findings are warnings by default and become build errors in
strict mode:

```json
{
  "security": {
    "strict": true,
    "secrets": { "scan": true },
    "csp": { "enabled": true }
  }
}
```

or with the CLI:

```bash
teloce build --security-report --strict-security
```

Security diagnostics can be suppressed only with a code and a reason:

```html
<!-- teloce-ignore S1001: reviewed static marketing markup -->
<div v-html="body"></div>
```

```js
// teloce-ignore S1010: non-sensitive UI preference
localStorage.setItem("theme", value);
```

See [Security diagnostics](security/security-diagnostics.md) for every rule,
suppression syntax and the report format.

## Build security report

`teloce build --security-report` writes:

- `dist/security-report.json` — files scanned, diagnostic counts, redacted
  secret findings, asset integrity metadata, CSP details and limitations.
- `dist/_headers` — recommended security headers for Netlify/Cloudflare-style
  static hosts.
- `dist/security/csp.json` — generated CSP policy, inline hashes and
  limitations.
- `manifest.json` — adds SHA-384 `integrity` metadata for emitted JS/CSS assets.

A clean report is not proof that an application is secure. The generated CSP is
a recommendation and is not verified in a real browser by the build. Secret
scanning is pattern-based. Backend authorization and CSRF validation remain the
application's responsibility.

## Server-side helpers

`teloce.security` provides framework-neutral Python helpers:

- `safe_next_url(value, default="/", allowed_hosts=..., allowed_origins=..., base_url=...)`
- `csrf_token`, `verify_csrf`, `extract_csrf_token`, `validate_csrf`, `csrf_cookie_settings`
- `security_headers(config, csp=..., nonce=..., hsts=...)`, `format_headers_file`
- `compute_sri`, `build_csp_policy`, `collect_csp_inputs`, `generate_csp_artifact`
- `scan_text`, `scan_project`, `redact_secret`
- `SecurityConfig`, `load_security_config`, `security_config_from_options`

See [Framework integration](security/framework-integration.md) for Flask,
FastAPI and Django examples.

## Example and lesson

- [Security hardening example](../examples/security/README.md) — strict build,
  `teloce/secure` helpers, CSRF, safe redirects, security headers and the build
  report wired into a small Flask app.
- [Lesson 49: security hardening from build to browser](lessons/49-security-hardening.md)
  — step-by-step walkthrough with code and a checklist.

## Guides and audits

- [Secure browser API](security/secure-api.md)
- [Sanitization](security/sanitization.md)
- [URL security](security/url-security.md)
- [CSRF protection](security/csrf.md)
- [Content Security Policy](security/content-security-policy.md)
- [Subresource Integrity](security/subresource-integrity.md)
- [Secret scanning](security/secret-scanning.md)
- [Framework integration](security/framework-integration.md)
- [Security diagnostics](security/security-diagnostics.md)
- [Threat model](security/threat-model.md)
- [Security audit](audits/security-audit.md)
- [Architecture audit](audits/architecture-audit.md)
- [Bug audit](audits/bug-audit.md)
