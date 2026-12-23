# Lesson 27: debug a production `.vel` application

Debug in layers and record the first failing boundary:

1. Run `teloce doctor --verbose`.
2. Run `teloce lint --strict` and compile the failing `.vel` file directly.
3. Open the debug dashboard locally and inspect its diagnostic location.
4. Check Network for the HTML shell, entry module, runtime, CSS, source map,
   and lazy chunks.
5. Check the browser console and preserve the generated module URL.
6. Call the Python API independently with the same request and payload.
7. Rebuild with a clean output directory and verify the manifest.
8. Reproduce the deployed failure with a production build, not HMR output.
9. For security findings, run `teloce build --security-report --strict-security`
   and inspect `dist/security-report.json` (S1001–S1010, suppressions, CSP
   limitations and redacted secret findings).

For a `403` on a POST, check the CSRF token flow (`validate_csrf()` on the server, `csrf` option on `HttpClient`). For a browser console CSP error, compare the `Content-Security-Policy` header with `dist/security/csp.json` inline hashes and external origins. For a blocked redirect, test `safe_next_url()` / `safeRedirect()` with an external and a protocol-relative value.

For a blank page, first check the mount element and entry module. For text that
disappears while typing, check whether a broad rerender replaces the input. For
stale UI, inspect service-worker and browser caches. For router failures, test
both direct navigation and refresh. Never publish debug traces or credentials
while collecting a bug report.
