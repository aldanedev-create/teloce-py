"""Framework-neutral CSRF helpers.

The frontend compiler cannot guarantee backend CSRF protection. These helpers
implement token generation, constant-time verification, token extraction and
secure cookie defaults for the host framework to wire into its request cycle.
"""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl

__all__ = [
    "SAFE_METHODS",
    "csrf_cookie_settings",
    "csrf_token",
    "extract_csrf_token",
    "validate_csrf",
    "verify_csrf",
]

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def csrf_token(nbytes: int = 32) -> str:
    """Return a URL-safe synchronizer token."""

    return secrets.token_urlsafe(max(16, int(nbytes)))


def verify_csrf(expected: str | None, provided: str | None) -> bool:
    """Constant-time comparison of the session token and the submitted token."""

    if not expected or not provided:
        return False
    return hmac.compare_digest(str(expected), str(provided))


def _cookie_mapping(cookies: Mapping[str, str] | str | None) -> dict[str, str]:
    if cookies is None:
        return {}
    if isinstance(cookies, str):
        parsed: dict[str, str] = {}
        for part in cookies.split(";"):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            if key.strip():
                parsed[key.strip()] = value.strip()
        return parsed
    return {str(key): str(value) for key, value in cookies.items()}


def extract_csrf_token(
    headers: Mapping[str, str] | None = None,
    cookies: Mapping[str, str] | str | None = None,
    form: Mapping[str, Any] | str | None = None,
    *,
    header_name: str = "X-CSRFToken",
    cookie_name: str = "csrftoken",
    field_name: str = "csrf_token",
) -> str | None:
    """Find a submitted CSRF token in headers, form data or cookies."""

    if headers:
        for name, value in headers.items():
            if str(name).lower() == header_name.lower() and value:
                return str(value)
    if form:
        if isinstance(form, str):
            form_data = dict(parse_qsl(form, keep_blank_values=True))
        else:
            form_data = {str(key): value for key, value in form.items()}
        if form_data.get(field_name):
            return str(form_data[field_name])
    cookie_data = _cookie_mapping(cookies)
    if cookie_data.get(cookie_name):
        return cookie_data[cookie_name]
    return None


def validate_csrf(
    method: str,
    *,
    expected: str | None = None,
    headers: Mapping[str, str] | None = None,
    cookies: Mapping[str, str] | str | None = None,
    form: Mapping[str, Any] | str | None = None,
    header_name: str = "X-CSRFToken",
    cookie_name: str = "csrftoken",
    field_name: str = "csrf_token",
) -> bool:
    """Validate a request using a synchronizer token or double-submit cookie.

    Safe methods pass. For mutating methods, ``expected`` is the server-side
    synchronizer token. When it is omitted, the cookie value is used as the
    expected double-submit token.
    """

    if str(method or "GET").upper() in SAFE_METHODS:
        return True
    cookie_data = _cookie_mapping(cookies)
    submitted = extract_csrf_token(
        headers,
        cookies,
        form,
        header_name=header_name,
        cookie_name=cookie_name,
        field_name=field_name,
    )
    if not submitted:
        return False
    if expected is None:
        expected = cookie_data.get(cookie_name)
    return verify_csrf(expected, submitted)


def csrf_cookie_settings(
    *,
    secure: bool = True,
    httponly: bool = False,
    samesite: str = "Lax",
    path: str = "/",
    max_age: int | None = None,
) -> dict[str, Any]:
    """Return secure cookie keyword arguments for Flask/Django integrations.

    Double-submit cookies must be readable by JavaScript, so ``httponly``
    defaults to False for that pattern. Synchronizer cookies can set it True.
    """

    normalized_samesite = str(samesite).strip().capitalize()
    if normalized_samesite not in {"Strict", "Lax", "None"}:
        raise ValueError("samesite must be Strict, Lax or None")
    if normalized_samesite == "None" and not secure:
        raise ValueError("SameSite=None cookies must also be Secure")
    settings: dict[str, Any] = {
        "path": path,
        "secure": bool(secure),
        "httponly": bool(httponly),
        "samesite": normalized_samesite,
    }
    if max_age is not None:
        settings["max_age"] = int(max_age)
    return settings
