# Subresource Integrity (SRI)

Subresource Integrity lets the browser refuse a script or stylesheet whose
content does not match a known cryptographic hash. Teloce computes SHA-384
hashes for emitted JS/CSS assets during `teloce build --security-report`.

## Computing hashes

```python
from teloce.security import compute_sri

compute_sri(b"console.log(1)", "sha384")
# "sha384-..."
```

`compute_sri(data, algorithm="sha384")` accepts `str` or `bytes` and supports
`sha256`, `sha384` and `sha512`. Invalid algorithm names raise `ValueError`.

## Build output

With `--security-report` (and `security.integrity` enabled, the default):

- Every emitted `.js`, `.mjs`, `.cjs` and `.css` file under `dist/` gets a
  SHA-384 SRI value in `security-report.json` under `integrity.assets`.
- `manifest.json` gains a top-level `integrity` map keyed by output path and an
  `integrity` field on matching `files` entries (and `entries.main` when present).
- No HTML is rewritten automatically. Use the manifest or report values to add
  `integrity="sha384-..."` to `<script>`/`<link>` tags in your server template.

```json
{
  "integrity": {
    "App.js": {
      "algorithm": "sha384",
      "integrity": "sha384-...",
      "bytes": 12345
    }
  }
}
```

Disable with `"security": {"integrity": false}`; the report then shows
`integrity.status: "skipped"` and the manifest has no `integrity` key.

## Compiler diagnostics

`S1006` warns when a template contains an external `<script src="https://...">`
or stylesheet/preload `<link href="https://...">` without an `integrity`
attribute. Add the hash (or vendor the asset in the build) to resolve it.

```html
<script src="https://cdn.example/lib.js"
        integrity="sha384-..."
        crossorigin="anonymous"></script>
```

## Limitations

- SRI only works for resources loaded with CORS (`crossorigin="anonymous"` for
  cross-origin assets); a CDN that does not send `Access-Control-Allow-Origin`
  will fail the integrity check.
- SRI protects against a compromised or changed CDN response, not against a
  malicious origin you explicitly trust.
- Dynamically imported ES modules (`import(...)`) do not use `<script
  integrity>`; their integrity is governed by HTTPS, CSP and supply-chain
  controls. Bundle them or serve them from a controlled origin.
- Hashes change whenever the asset changes; regenerate the HTML references on
  every deploy (use `manifest.json` or your template layer). Hashed filenames
  plus long-lived caching are complementary to SRI.
- The build computes hashes after minification/bundling, so reference the final
  emitted asset, not a source file.

## Tests

- `tests/security/test_security_helpers.py::TestCspAndIntegrity::test_compute_sri`
- `tests/security/test_security_build.py::TestSecurityReportBuild::test_report_outputs_and_manifest_integrity`
- `tests/security/test_security_compiler.py::TestScriptAndExpressionDiagnostics::test_external_script_and_link_require_integrity`
