# CSRF protection

Teloce is a UI framework; it cannot make a backend CSRF-safe by itself. The
browser client can attach a CSRF token to state-changing requests, and
`teloce.security.csrf` provides server-side token helpers for Python frameworks.

## Browser: `HttpClient` CSRF support

`HttpClient` in `teloce/network` already supports CSRF options:

```js
import { HttpClient } from "teloce/runtime";

const http = new HttpClient({
  baseURL: "/api",
  credentials: "same-origin",
  csrf: {
    enabled: true,
    cookieName: "csrftoken",
    headerName: "X-CSRFToken",
    // Optional: supply a token explicitly (for example from a meta tag).
    // token: () => document.querySelector('meta[name="csrf-token"]')?.content,
  },
});

await http.post("/account", { name });
```

Behavior:

- The token is attached only to unsafe methods (`POST`, `PUT`, `PATCH`,
  `DELETE`); safe methods are left alone.
- It is attached only to trusted same-origin/`baseURL` targets; requests to
  other origins never receive the token.
- The token is read from `csrf.token` (string or function) or the configured
  cookie, then sent in `csrf.headerName` (default `X-CSRFToken`).
- Cookies are not sent cross-origin with `credentials: "same-origin"`; do not
  switch to `credentials: "include"` with wildcard CORS.

## Server helpers

```python
from teloce.security import (
    csrf_cookie_settings,
    csrf_token,
    extract_csrf_token,
    validate_csrf,
    verify_csrf,
)
```

### Synchronizer token pattern

1. On session creation/login, generate `token = csrf_token()` and store it in
   the server-side session.
2. Expose it to the page (meta tag, cookie, or Jinja/Jinax variable) for the
   browser client.
3. On every mutating request validate the submitted token against the session
   token.

```python
token = csrf_token()
session["csrf_token"] = token

@app.before_request
def csrf_protect():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if not validate_csrf(
            request.method,
            expected=session.get("csrf_token"),
            headers=request.headers,
            form=request.form,
            cookies=request.cookies,
            header_name="X-CSRFToken",
        ):
            abort(403)
```

`verify_csrf(expected, provided)` uses `hmac.compare_digest` and returns `False`
for missing/empty values. `validate_csrf()` returns `True` for safe methods
(`GET`, `HEAD`, `OPTIONS`, `TRACE`).

### Double-submit cookie pattern

If no server-side session token is supplied (`expected=None`),
`validate_csrf()` uses the configured cookie value as the expected token and
compares it with the submitted header/form token.

```python
response.set_cookie(
    "csrftoken",
    csrf_token(),
    **csrf_cookie_settings(secure=True, httponly=False, samesite="Lax"),
)
```

Double-submit cookies require the cookie to be readable by JavaScript unless a
separate token delivery mechanism is used. Prefer the synchronizer pattern for
high-value actions and set `httponly=True` when the cookie does not need to be
read by JavaScript.

### Token extraction

`extract_csrf_token(headers, cookies, form, header_name="X-CSRFToken",
cookie_name="csrftoken", field_name="csrf_token")` checks in order:

1. header (case-insensitive name match);
2. form field;
3. cookie.

Cookie strings with multiple cookies (`"a=1; csrftoken=..."`) are parsed
correctly.

### Cookie settings

`csrf_cookie_settings(secure=True, httponly=False, samesite="Lax", path="/",
max_age=None)` validates `samesite` (`Strict`, `Lax`, `None`) and rejects
`SameSite=None` without `Secure`.

## Framework examples

### Flask

```python
from flask import Flask, abort, request, session
from teloce.security import csrf_token, validate_csrf

app = Flask(__name__)
app.secret_key = "load-from-environment"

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
```

### FastAPI

```python
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from teloce.security import validate_csrf

app = FastAPI()

@app.middleware("http")
async def csrf_middleware(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        form = await request.form() if request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded") else None
        ok = validate_csrf(
            request.method,
            expected=request.session.get("csrf_token"),
            headers=request.headers,
            form=form,
            cookies=request.cookies,
        )
        if not ok:
            return JSONResponse({"detail": "CSRF validation failed"}, status_code=403)
    return await call_next(request)
```

(Use your session middleware of choice; `request.session` is illustrative.)

### Django

```python
from django.http import HttpResponseForbidden
from teloce.security import validate_csrf

class TeloceCsrfMiddleware:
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
        return self.get_response(request)
```

The runnable [`examples/security`](../../examples/security/README.md) app wires the synchronizer token into Flask and `HttpClient`. See also [Lesson 49](../lessons/49-security-hardening.md).

## Limits

- The frontend cannot enforce CSRF validation; a malicious site can still send
  requests directly to your API. Only server-side validation protects state.
- Do not expose tokens to third-party origins; `HttpClient` avoids sending the
  CSRF token to untrusted targets, but CORS and cookie settings must also be
  restricted.
- Prefer SameSite cookies (`Lax` or `Strict`) in addition to token validation.
- Use HTTPS (`Secure` cookies) in production.
- Rotate tokens on login/logout and consider per-request tokens for sensitive
  actions.

## Tests

`tests/security/test_security_helpers.py::TestCsrf` covers token generation,
constant-time verification, extraction precedence, cookie parsing, safe
methods, double-submit fallback and cookie setting validation.
`tests/runtime/network.test.mjs` covers browser header attachment, safe method
exclusion and foreign-origin exclusion.
