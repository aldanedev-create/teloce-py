# Sanitization

Teloce sanitizes `v-html` output by default. The shared runtime, the standalone
runtime and the inline compiler runtime all use an allowlist sanitizer; the
shared runtime and `teloce/secure` use `sanitize()` from `src/teloce/runtime/secure.js`.

## What is allowed

Default allowed elements are passive text/formatting/table/icon markup:

`a`, `abbr`, `b`, `blockquote`, `br`, `caption`, `cite`, `code`, `col`,
`colgroup`, `dd`, `del`, `details`, `div`, `dl`, `dt`, `em`, `figcaption`,
`figure`, `h1`–`h6`, `hr`, `i`, `img`, `ins`, `kbd`, `li`, `mark`, `ol`, `p`,
`pre`, `q`, `s`, `samp`, `small`, `span`, `strong`, `sub`, `summary`, `sup`,
`table`, `tbody`, `td`, `tfoot`, `th`, `thead`, `time`, `tr`, `u`, `ul`, `var`,
`wbr`, and a small passive SVG subset (`svg`, `path`, `circle`, `rect`, `line`,
`polyline`, `polygon`, `g`, `text`, `tspan`).

Default allowed attributes: `alt`, `class`, `colspan`, `height`, `href`, `id`,
`rel`, `role`, `rowspan`, `src`, `srcset`, `target`, `title`, `width`,
`xlink:href`, SVG presentation attributes, `aria-*` and `data-*`.

Removed entirely: `script`, `style`, `iframe`, `frame`, `frameset`, `object`,
`embed`, `link`, `meta`, `base`, `form`, `input`, `button`, `textarea`,
`select`, `option`, `optgroup`, `template`, `noscript`, `math`, `foreignobject`,
SVG animation elements (`animate`, `animatemotion`, `animatetransform`, `set`),
`use`, `audio`, `video`, `source`, `track`, `canvas`, `marquee`, `portal`.

Unknown elements are unwrapped: their children are kept but the element itself
is removed. Comments are removed.

## Attribute rules

- `on*` event handler attributes, `srcdoc` and `formaction` are removed.
- Attributes outside the allowlist (except `aria-*` and `data-*`) are removed.
- `style` is removed unless `allowStyle: true` is passed and the value does not
  contain `url(`, `expression(`, `@import`, `javascript:`, `vbscript:` or
  `behavior:`. Prefer moving styles to CSS.
- `target` must be `_self`, `_blank`, `_parent` or `_top`. `_blank` receives
  `rel="noopener noreferrer"` (existing tokens are preserved).
- URL attributes (`href`, `src`, `action`, `formaction`, `xlink:href`, `poster`,
  `background`, `cite`, `data`) are checked with the same URL policy as
  `safeUrl`: `http:`, `https:`, `mailto:`, `tel:` and relative URLs are allowed;
  `javascript:`, `vbscript:`, `data:`, `file:`, protocol-relative (`//...`) and
  backslash/control-character tricks are removed.
- `srcset` is validated candidate by candidate; the whole attribute is removed
  if any candidate is unsafe.
- `data:image/png|jpeg|gif|webp|avif;base64,...` is only allowed on `<img>` when
  `allowDataImages: true`; `data:image/svg+xml` is always rejected.
- HTML entities such as `&#106;`, `&#x6a;`, `&colon;` and `&amp;#106;` are
  decoded before scheme checks so encoded `javascript:` URLs are rejected.

## The `v-html` path

- `<div v-html="value">` renders `sanitize(value)`.
- `<div v-html="sanitize(value)">` is recognized by the compiler (`S1001` is
  not emitted) and renders the already sanitized result.
- `<div v-html="trusted(value, 'reason')">` is recognized when a non-empty
  reason is present. The runtime skips sanitization only for values carrying the
  `trusted()` marker. `isTrustedHtml` checks a non-enumerable symbol, so a
  plain string cannot forge it.
- The compiled runtime's URL attribute guard also blocks dangerous values
  assigned through dynamic bindings (`:href`, `:src`, `:poster`, etc.).

## Standalone runtime

The standalone CDN runtime inlines an equivalent allowlist sanitizer and reads
`teloce.config.allowRawHtml`. Setting `allowRawHtml: true` disables sanitization
for backwards compatibility and is unsafe for untrusted input; keep it false
(the default). The standalone sanitizer blocks all `data:` URLs and strips
inline `style` attributes.

## Limits and caveats

- The sanitizer is a DOM-based allowlist, not a full HTML5 security parser. It
  intentionally keeps a small set of safe elements and strips everything else.
  Do not expand the allowlist casually; adding an element or attribute can
  reopen XSS vectors.
- Sanitization runs in the browser on the final DOM. If an attacker can inject
  markup into the server-rendered HTML before hydration, sanitize on the server
  as well or escape the value.
- `trusted()` is an explicit developer assertion. A wrong reason or a value
  built from untrusted input bypasses sanitization entirely.
- The sanitizer removes dangerous markup; it does not neutralize phishing text,
  misleading links to external sites, or CSS-free layout attacks.
- Allowing `data-*` attributes is convenient for framework metadata but means
  application code must not blindly interpret attacker-controlled `data-*`
  values as trusted configuration.
- Server-side sanitization should use a maintained HTML sanitizer (for example
  Bleach or nh3) when the server must accept rich HTML; Teloce's browser
  sanitizer is a defense-in-depth layer.

## Regression coverage

- `tests/runtime/secure.test.mjs`: scripts/styles/forms/frames, event handlers,
  encoded schemes, SVG active content, `_blank` rel, data images, style
  allowlist, `trusted()`.
- `tests/runtime/compiled.test.mjs` and `tests/runtime/standalone.test.mjs`:
  runtime binding and standalone sanitizer behavior.
- `tests/generated/components.test.mjs`: generated `v-html` behavior in built
  components.
