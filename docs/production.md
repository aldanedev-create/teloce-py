# Production checklist

Compile at build time and deploy the generated artifact:

```bash
teloce build --out-dir dist --bundle --source-map --hash-assets --security-report --strict-security
```

MinifyJS is the default production minifier and bundle backend; it requires no
Node.js. See [native MinifyJS builds](minifyjs.md) for configuration, source maps,
external dependencies, and build reports.

Before deploying:

1. pin the Teloce-Py version and Python version;
2. run the Python test suite and browser tests for critical flows;
3. serve hashed assets with immutable cache headers;
4. keep source maps private if they reveal source or internal paths;
5. run `teloce build --security-report --strict-security` and review
   `dist/security-report.json`, `dist/_headers` and `dist/security/csp.json`;
6. configure a strict Content Security Policy appropriate for your app (the
   generated policy is a reviewed starting point, not verified in a browser);
7. sanitize any value used by `v-html` (`sanitize()`/`trusted()` from
   `teloce/secure`) and validate dynamic URLs with `safeUrl()`;
8. add CSRF protection to state-changing APIs (`teloce.security.validate_csrf()`
   or your framework's middleware) and validate redirects with `safe_next_url()`;
9. authenticate and authorize every API route;
10. keep secrets out of browser sources; confirm the secret scan is clean;
11. add error reporting for both Python and browser errors;
12. test the compiled output in the browsers you support.

The examples intentionally use in-memory data and development servers. They are teaching examples, not a security boundary or a deployment configuration. See the [security guide](security.md), [framework integration](security/framework-integration.md) and the runnable [`examples/security`](../examples/security/README.md) app for the end-to-end wiring.

## Release process

1. Install pinned dependencies in a clean environment.
2. Run linting, unit tests, compiler tests, and browser tests.
3. Run `teloce build --out-dir dist --source-map --hash-assets --bundle --security-report --strict-security`.
4. Inspect the build and security reports and fail CI if any component or security finding fails.
5. Publish only the generated assets and required Python application files.
6. Serve hashed assets with long-lived cache headers.
7. Roll back the complete application and asset set together.

Do not expose debug servers, source maps, development HMR endpoints, or
development secrets in a public deployment. The Django scanner example needs
additional SSRF and egress controls before it can be internet-facing.

## Building in memory (optional)

For development, tests, read-only filesystems and single-process servers you can skip the `dist/` folder:

```python
from teloce.build.memory import build_in_memory

assets = build_in_memory(PROJECT_ROOT)                 # builds once, keeps the files in memory
app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {"/static": assets.wsgi_app("static")})   # Flask
# FastAPI / Starlette: app.mount("/static", assets.asgi_app("static"))
```

The build runs into a temporary folder that is deleted afterwards, so nothing is left in your project. Only files that
exist in the build are served (no path traversal), with the right MIME type, an `ETag` (304 on a match) and
`X-Content-Type-Options: nosniff`. Pass `max_age=` for long-lived caching of hashed files.

Keep using `teloce build` (disk) for deployments: with several workers every process would build its own copy, and a CDN or
upload step needs real files. The in-memory build is identical to the disk build except for the timestamp in
`manifest.json`.
