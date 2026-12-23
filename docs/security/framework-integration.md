# Framework integration

Teloce's Python security helpers are framework-neutral. This page shows how to
wire them into Flask, FastAPI, Django and Flaxon-style hosts. They do not
replace authentication or authorization.

For a complete working Flask wiring (strict build, CSRF, safe redirects, generated CSP header), see [`examples/security`](../../examples/security/README.md) and [Lesson 49](../lessons/49-security-hardening.md).

## Static deployment (`_headers`)

`teloce build --security-report` writes `dist/_headers` for hosts that support
Netlify/Cloudflare header files:

```text
/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  Content-Security-Policy: default-src 'self'; ...
```

Upload the file with the rest of `dist/`. HSTS is only included when
`security.headers.hsts` is true; enable it only on HTTPS deployments.

## Flask

```python
from flask import Flask, abort, redirect, render_template, request, session
from teloce.security import (
    csrf_token,
    safe_next_url,
    security_headers,
    validate_csrf,
)

app = Flask(__name__)
app.secret_key = "load-from-environment"

@app.after_request
def add_security_headers(response):
    for name, value in security_headers().items():
        response.headers.setdefault(name, value)
    return response

@app.before_request
def protect_mutations():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if not validate_csrf(
            request.method,
            expected=session.get("csrf_token"),
            headers=request.headers,
            form=request.form,
            cookies=request.cookies,
        ):
            abort(403)

@app.get("/login")
def login():
    session["csrf_token"] = csrf_token()
    return render_template("login.html", csrf_token=session["csrf_token"])

@app.post("/login")
def do_login():
    # ... authenticate ...
    next_url = safe_next_url(
        request.form.get("next"),
        default="/dashboard",
        base_url=request.host_url,
    )
    return redirect(next_url)
```

For per-request CSP nonces, build the header in the handler:

```python
from secrets import token_urlsafe
from teloce.security import build_csp_policy, security_headers

@app.after_request
def add_nonce_csp(response):
    nonce = token_urlsafe(16)
    policy = build_csp_policy(nonce=nonce)["policy"]
    for name, value in security_headers(csp=policy).items():
        response.headers.setdefault(name, value)
    response.headers["Content-Security-Policy"] = policy
    return response
```

Pass the same nonce to inline bootstrap scripts in the template (Teloce's
`teloce.server.document` helpers support nonce placeholders).

## FastAPI

```python
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from teloce.security import (
    build_csp_policy,
    safe_next_url,
    security_headers,
    validate_csrf,
)

app = FastAPI()

@app.middleware("http")
async def security_middleware(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        content_type = request.headers.get("content-type", "")
        form = None
        if content_type.startswith(("application/x-www-form-urlencoded", "multipart/form-data")):
            form = await request.form()
        if not validate_csrf(
            request.method,
            expected=request.session.get("csrf_token"),
            headers=request.headers,
            form=form,
            cookies=request.cookies,
        ):
            return JSONResponse({"detail": "CSRF validation failed"}, status_code=403)
    response = await call_next(request)
    for name, value in security_headers().items():
        response.headers.setdefault(name, value)
    return response

@app.get("/redirect")
def redirect_to_next(next: str | None = None, request: Request = None):
    target = safe_next_url(
        next,
        default="/dashboard",
        base_url=str(request.base_url) if request else None,
    )
    return {"next": target}
```

`request.session` is illustrative; use your session middleware. For nonce-based
CSP, build the policy in middleware and inject the nonce into the HTML response.

## Django

```python
from django.http import HttpResponseForbidden
from teloce.security import safe_next_url, security_headers, validate_csrf

class TeloceSecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not validate_csrf(
                request.method,
                expected=request.session.get("csrf_token"),
                headers=request.headers,
                form=request.POST,
                cookies=request.COOKIES,
            ):
                return HttpResponseForbidden("CSRF validation failed")
        response = self.get_response(request)
        for name, value in security_headers().items():
            response.setdefault(name, value)
        return response

def post_login_redirect(request):
    target = safe_next_url(
        request.POST.get("next"),
        default="/dashboard",
        allowed_hosts=[],
        base_url=request.build_absolute_uri("/"),
    )
    return target
```

Add the middleware in `MIDDLEWARE`. Django's own CSRF middleware can be used
alongside or instead; do not disable it without an equivalent control.

## Flaxon / custom ASGI or WSGI hosts

- Apply `security_headers()` in your response wrapper for every HTML and API
  response.
- Validate `safe_next_url()` before any redirect.
- Validate CSRF tokens in a `before_request` hook or middleware for mutating
  methods.
- Use `teloce.build.build_project()` / `Builder(options={"security_report": True})`
  in the build step and serve `dist/_headers` or translate the same headers.
- For nonce CSP, generate a nonce per response, call `build_csp_policy(nonce=...)`
  and thread the nonce into rendered HTML.

## Server-rendered / Jinja templates

- Keep `autoescape` enabled; do not mark user values as safe.
- Put the CSRF token in a `<meta name="csrf-token" content="{{ csrf_token }}">`
  tag or cookie and configure `HttpClient` accordingly.
- For inline bootstrap scripts, use a nonce attribute matching the CSP nonce.
- Use `integrity` attributes on external scripts/styles (see
  [Subresource Integrity](subresource-integrity.md)) and reference final hashed
  assets from `manifest.json`.

## Static assets and SRI

`manifest.json` includes SHA-384 SRI metadata when built with
`--security-report`:

```python
import json
from pathlib import Path

manifest = json.loads(Path("dist/manifest.json").read_text())
integrity = manifest.get("integrity", {})
app_js = "static/js/App.js"
# render <script type="module" src="/static/js/App.js"
#   integrity="sha384-..." crossorigin="anonymous"></script>
```

Only add `integrity` for assets actually served from a CORS-enabled origin or
same-origin; see the SRI limitations.

## Testing your wiring

- `tests/security/test_security_helpers.py` exercises the helpers directly.
- `tests/security/test_security_build.py::TestSecurityCli` builds a project and
  checks the report, `_headers` and CSP artifacts.
- Add integration tests that send a mutating request without a CSRF token and
  assert a 403 response, and a redirect request with an external `next` value
  and assert it falls back to the default.
