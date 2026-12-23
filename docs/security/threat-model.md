# Threat model

This document describes what Teloce's security features protect against and
what remains the application's responsibility.

## Assets

- User sessions, credentials, API tokens and CSRF tokens.
- User data rendered in pages and API responses.
- Server-side secrets (API keys, database URLs, signing keys).
- Application integrity: generated JavaScript/CSS, static assets, HTML entry
  points and build artifacts.
- User trust in the origin: no injected scripts, no misleading redirects, no
  clickjacking or credential phishing.

## Actors and trust boundaries

| Actor | Trust | Boundary |
|---|---|---|
| Developer / build pipeline | Trusted | Source code, config, dependencies, build output. |
| Application server | Trusted for authz, untrusted for HTML injection if it reflects input | HTTP responses, SSR HTML, JSON. |
| Browser runtime | Partially trusted; executes generated JS and third-party scripts | DOM, storage, network, `postMessage`, cookies. |
| End user input | Untrusted | Form fields, URLs, query params, rich text, API responses. |
| Third-party CDNs/libraries | Untrusted supply chain unless pinned/integrity-checked | External scripts/styles, `teloce/secure` only accepts reviewed origins. |
| Cross-origin windows/iframes | Untrusted unless explicitly allowed | `postMessage`, iframe embedding. |
| Network attacker | Untrusted | TLS protects transport; CSP/SRI/HSTS reduce impact of compromise. |

Teloce is a client-side UI compiler. It sits at the browser boundary and at the
compiler/build boundary; it does not enforce server-side authorization.

## Threats and mitigations

### Cross-site scripting (XSS) via `v-html` or DOM sinks

- **Threat:** attacker-controlled HTML executes script through `v-html`,
  `innerHTML`, `insertAdjacentHTML` or an event handler.
- **Mitigations:** `v-html` sanitized by default with an allowlist; `trusted()`
  requires an explicit reason; `S1001` diagnostics; `S1004` diagnostics for
  inline script/events/`eval`/`document.write`/wildcard `postMessage`;
  expression evaluator rejects `eval`/`Function` and dangerous property paths;
  CSP blocks inline/untrusted script.
- **Residual:** `trusted()` bypasses sanitization; sanitizer allowlist cannot
  neutralize all content attacks; DOM XSS in third-party scripts is out of
  scope; server-rendered HTML must be escaped server-side.

### Open redirect and dangerous URLs

- **Threat:** `?next=https://evil` or `javascript:` URL in a link/redirect.
- **Mitigations:** `safe_next_url()` on the server, `safeRedirect()` and
  `safeUrl()` in the browser, runtime URL guard, `S1002`/`S1007` diagnostics,
  encoded/control/backslash/protocol-relative rejection.
- **Residual:** an allowlisted external origin can still phish; authorization
  for target pages must be server-side.

### CSRF

- **Threat:** a malicious site triggers authenticated state changes.
- **Mitigations:** `HttpClient` attaches a CSRF token only to unsafe methods and
  trusted targets; Python `csrf_token`/`validate_csrf`/`verify_csrf` helpers;
  secure cookie defaults; SameSite guidance.
- **Residual:** the server must actually validate tokens on every mutating
  endpoint; CORS and cookie attributes must be configured correctly.

### Prototype pollution

- **Threat:** attacker-controlled keys reach `__proto__`/`constructor.prototype`
  through expressions or `safeSet`-like helpers.
- **Mitigations:** safe evaluator blocked keys, `__setSafePath` blocks dangerous
  path segments, `safeGet`/`safeSet` reject dangerous keys, `S1008` diagnostics.
- **Residual:** arbitrary JavaScript in component methods or third-party code
  can still pollute prototypes; avoid merging untrusted objects.

### Client-side credential leakage

- **Threat:** secrets accidentally shipped in `.vel`/JS/HTML/source maps, or
  tokens persisted in `localStorage` and stolen via XSS.
- **Mitigations:** secret scanner with redaction, `S1005`, `S1010` diagnostics,
  `tokenStore` in-memory helper, guidance to use HttpOnly/Secure/SameSite
  cookies.
- **Residual:** anything shipped to the browser is public; regex scanning misses
  novel formats; XSS can still read in-memory tokens.

### Supply-chain and CDN compromise

- **Threat:** a compromised CDN or dependency serves malicious JS/CSS.
- **Mitigations:** `S1006` diagnostic, SHA-384 SRI metadata in `manifest.json`
  and `security-report.json`, CSP origin restrictions.
- **Residual:** SRI requires CORS and is not applied automatically to dynamic
  imports; vendoring/pinning dependencies and lockfiles remain necessary.

### Clickjacking, iframe embedding and `postMessage` abuse

- **Threat:** app framed by attacker, or embedded content escapes sandbox, or
  wildcard `postMessage` leaks data to any window.
- **Mitigations:** CSP `frame-ancestors` (default `'none'`), `S1009` iframe
  diagnostics, `postMessage`/`onMessage` helpers requiring explicit origins,
  embed resize script uses a derived target origin instead of `*`.
- **Residual:** `allow-scripts` + `allow-same-origin` is rejected by diagnostic
  but developers can suppress it; cross-origin embeds must be reviewed.

### Secret exfiltration through headers/misconfiguration

- **Threat:** missing security headers, weak HSTS, overly permissive CSP,
  unsafe `_headers`.
- **Mitigations:** generated `_headers`, `security_headers()`, HSTS opt-in,
  CSP `'unsafe-eval'` refusal, `verified: false` + limitations in report.
- **Residual:** generated CSP is not browser-verified; deployment platforms may
  ignore `_headers`; per-response nonces require server integration.

## Out of scope

- Server-side authentication, authorization, session management and access
  control logic.
- SQL/NoSQL injection, SSRF, deserialization and server-side template injection
  in application code.
- Network/TLS configuration, WAF, DDoS protection and operating system
  hardening.
- Security of third-party Python/JavaScript dependencies beyond known build
  warnings.
- Complete JavaScript taint analysis or runtime sandboxing of arbitrary
  developer code.

## Security assumptions

- HTTPS is used in production; HSTS is enabled only after confirming HTTPS.
- The build pipeline and source repository are trusted; generated artifacts are
  deployed intact.
- The server escapes dynamic values in Jinja/Jinax templates and validates
  authorization for every route and API.
- Developers review and rotate any secret that the scanner reports, even if it
  is later suppressed as a test fixture.
