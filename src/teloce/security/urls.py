"""Server-side URL validation helpers."""

from __future__ import annotations

import html
import re
from urllib.parse import urlsplit, urlunsplit

__all__ = ["safe_next_url"]

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_ENTITY_RE = re.compile(r"&(?:#x([0-9a-fA-F]+)|#(\d+)|(colon|tab|newline|amp));?", re.IGNORECASE)
_ALLOWED_DATA_IMAGE_RE = re.compile(
    r"^data:image/(?:png|jpe?g|gif|webp|avif);base64,[a-z0-9+/=\s]+$", re.IGNORECASE
)


def _decode_entities(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        if match.group(1):
            try:
                code = int(match.group(1), 16)
                return chr(code) if code <= 0x10FFFF else match.group(0)
            except ValueError:
                return match.group(0)
        if match.group(2):
            try:
                code = int(match.group(2), 10)
                return chr(code) if code <= 0x10FFFF else match.group(0)
            except ValueError:
                return match.group(0)
        named = (match.group(3) or "").lower()
        if named == "colon":
            return ":"
        if named == "tab":
            return "\t"
        if named == "newline":
            return "\n"
        if named == "amp":
            return "&"
        return match.group(0)

    text = value
    for _ in range(2):
        text = html.unescape(_ENTITY_RE.sub(replace, text))
    return text


def _scheme(value: str) -> str | None:
    """Return the lower-case scheme (without ``:``) or None for a relative URL."""

    match = _SCHEME_RE.match(value)
    if not match:
        return None
    # A colon after a slash/query/hash is part of a path, not a scheme.
    colon = value.find(":")
    slash = min((index for index in (value.find("/"), value.find("?"), value.find("#")) if index >= 0), default=-1)
    if slash >= 0 and slash < colon:
        return None
    candidate = value[:colon]
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*", candidate):
        return None
    return candidate.lower()


def _is_dangerous_url(value: str, *, allow_data_images: bool = False) -> bool:
    """Return True for a URL that a browser could treat as active content."""

    text = _decode_entities(str(value or "")).strip()
    if not text:
        return False
    if _CONTROL_RE.search(text):
        return True
    if text.startswith(("//", "/\\", "\\\\")):
        return True
    scheme = _scheme(text)
    if scheme is None:
        return "\\" in text
    if scheme == "data":
        return not (allow_data_images and bool(_ALLOWED_DATA_IMAGE_RE.fullmatch(text)))
    return scheme not in {"http", "https", "mailto", "tel"}


def _origin(value: str, base: str | None) -> str | None:
    try:
        parsed = urlsplit(value if _scheme(value) else _join(base, value))
    except ValueError:
        return None
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _join(base: str | None, value: str) -> str:
    if not base:
        return value
    if value.startswith("/"):
        parsed = urlsplit(base)
        return f"{parsed.scheme}://{parsed.netloc}{value}"
    return value


def safe_next_url(
    value: object,
    default: str = "/",
    *,
    allowed_hosts: list[str] | tuple[str, ...] | None = None,
    allowed_origins: list[str] | tuple[str, ...] | None = None,
    base_url: str | None = None,
) -> str:
    """Validate a post-login/next redirect target.

    Only same-origin paths (or absolute URLs for explicitly allowed origins)
    are returned. Everything else becomes ``default``.
    """

    fallback = str(default or "/")
    if value is None:
        return fallback
    text = _decode_entities(str(value)).strip()
    if not text:
        return fallback
    if _CONTROL_RE.search(text) or "\\" in text:
        return fallback
    if text.startswith(("//", "/\\")):
        return fallback
    # Encoded leading slash/backslash tricks can be decoded by proxies.
    if re.match(r"^/(?:%2f|%5c)", text, re.IGNORECASE):
        return fallback

    scheme = _scheme(text)
    if scheme is None:
        # Relative URL without a scheme: same-origin by definition.
        if text.startswith("/") or ":" not in text.split("/", 1)[0]:
            return text
        return fallback

    if scheme not in {"http", "https"}:
        return fallback
    try:
        parsed = urlsplit(text)
    except ValueError:
        return fallback
    if not parsed.netloc:
        return fallback
    host = (parsed.hostname or "").lower()
    if parsed.port:
        host = f"{host}:{parsed.port}"
    origins = {str(item).lower().rstrip("/") for item in (allowed_origins or ())}
    hosts = {str(item).lower() for item in (allowed_hosts or ())}
    base_origin = _origin(base_url, None) if base_url else None
    target_origin = _origin(text, base_url)
    same_origin = bool(base_origin and target_origin and base_origin == target_origin)
    if same_origin:
        return urlunsplit(("", "", parsed.path or "/", parsed.query, parsed.fragment))
    if target_origin and target_origin in origins:
        return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path or "/", parsed.query, parsed.fragment))
    if host in hosts or (parsed.hostname or "").lower() in hosts:
        return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path or "/", parsed.query, parsed.fragment))
    return fallback
