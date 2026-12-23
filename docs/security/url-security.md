# URL security

Teloce validates URLs in three places: template diagnostics (`S1002`), the
compiled runtime attribute guard, and explicit helpers for scripts and server
code.

## Threat: dangerous URL schemes

Attackers commonly try `javascript:`, `vbscript:`, `data:text/html`, `file:`,
protocol-relative URLs (`//evil.example`), backslashes and control characters
to turn a link, image, redirect or form action into script execution or an
unexpected cross-origin request. Browsers also decode HTML entities and strip
certain control characters from URL attributes, so a naive prefix check can be
bypassed with values such as:

- `java\tscript:alert(1)`
- `&#106;avascript:alert(1)`
- `&#x6a;avascript:alert(1)`
- `&colon;` / `&tab;` / `&newline;` entities
- `&amp;#106;avascript:alert(1)` (double-encoded)
- `//evil.example/x` (protocol-relative)
- `https://example.com\@evil.example/` (backslash confusion)
- `/\\evil.example` and `\\evil.example`

Teloce decodes numeric and named entities (including `&amp;` wrapping) up to two
passes, rejects all control characters and backslashes, rejects
protocol-relative URLs by default, and compares the parsed origin when
`allowedOrigins` is configured.

## Browser: `safeUrl(value, options?)`

```js
import { safeUrl } from "teloce/secure";

const href = safeUrl(userValue); // "" when rejected
```

Allowed by default: `http:`, `https:`, `mailto:`, `tel:` and relative URLs
(`/path`, `path`, `?query`, `#hash`). Rejected by default: `javascript:`,
`vbscript:`, `data:`, `file:`, protocol-relative and malformed schemes.

Options:

| Option | Default | Meaning |
|---|---|---|
| `allowedProtocols` | `http:`, `https:`, `mailto:`, `tel:` | Schemes accepted for absolute URLs. |
| `allowRelative` | `true` | Set `false` to require an absolute URL. |
| `allowProtocolRelative` | `false` | Allow `//host/path` only when `base`/`location` resolves it to an allowed origin. |
| `allowData` | `false` | Allow any `data:` URL. Avoid with untrusted input. |
| `allowDataImages` | `false` | Allow base64 raster `data:image/*` URLs; SVG data URLs stay rejected. |
| `allowedOrigins` | none | When set for `http(s)` URLs, require the parsed origin to match one of these origins (or the `base` origin). |
| `base` | `location.href` | Base used to resolve relative/protocol-relative URLs. |

The compiled runtime calls `safeUrl(value, { allowDataImages: false })` before
setting URL attributes and removes the attribute when it returns `""`.

## Browser: `safeRedirect(value, options?)`

```js
import { safeRedirect } from "teloce/secure";

location.assign(safeRedirect(params.next, {
  fallback: "/",
  allowedOrigins: ["https://partner.example"],
}));
```

- Same-origin relative paths are returned unchanged.
- Absolute `http(s)` URLs on the current origin are reduced to
  `pathname + search + hash`.
- Absolute URLs on `allowedOrigins` are allowed as absolute URLs.
- `allowedDestinations` can list exact allowed values.
- Everything else (including `javascript:`, `data:`, protocol-relative,
  backslashes and control characters) returns `fallback` (default `/`).

## Server: `safe_next_url()`

```python
from teloce.security import safe_next_url

next_url = safe_next_url(
    request.args.get("next"),
    default="/dashboard",
    allowed_hosts=["docs.partner.test"],
    allowed_origins=["https://partner.test"],
    base_url=request.host_url,
)
```

Behavior:

- Rejects empty values, control characters, backslashes, protocol-relative URLs
  and encoded leading slash/backslash tricks (`/%2f`, `/%5c`).
- Only `http`/`https` absolute URLs are considered.
- Same-origin absolute URLs are converted to relative paths.
- Allowed origins/hosts are returned; everything else becomes `default`.
- Relative paths and queries are preserved.

Use it for login/logout `next` parameters, OAuth callbacks, email links and any
server-side redirect. Do not redirect to user input without it.

## Compiler diagnostics

`S1002` fires for:

- static URL attributes with a dangerous scheme or control characters;
- dangerous `srcset` candidates;
- dynamic `:href`, `:src`, `:action`, `:formaction`, `:xlink:href`, `:poster`,
  `:background`, `:cite` and `:srcset` bindings unless wrapped in `safeUrl()` or
  `safeRedirect()` imported from `teloce/secure`.

```vel
<a :href="safeUrl(next)">Continue</a>
```

## Limits

- Browser URL validation cannot stop a malicious server or an already-compromised
  page; it reduces injection sinks.
- `allowedOrigins` must include scheme and host (and port when non-default);
  origins are compared after URL parsing, not by string prefix.
- `safeRedirect` is not an authorization check. If users may only redirect to
  pages they can access, enforce that on the server.
- Custom protocols can be allowed explicitly, but every allowed scheme should be
  reviewed for handler abuse.
