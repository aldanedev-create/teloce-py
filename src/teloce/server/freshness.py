"""HTTP freshness helpers for hosts that serve Teloce SSR output.

Teloce does not own the HTTP response. These helpers only format headers and
check validators; the host decides when to send them. A shell must never be
cached with per-user data, so ``revalidate`` refuses a request context when
the caller asserts the shell is cacheable.
"""

from __future__ import annotations

import hashlib

from teloce.server.renderer import SSRRenderError


def cache_control(
    *,
    max_age=None,
    s_maxage=None,
    stale_while_revalidate=None,
    must_revalidate=False,
    private=False,
):
    """Build a Cache-Control value from explicit integer seconds."""
    if max_age == 0 and s_maxage is None and stale_while_revalidate is None:
        return "no-cache"
    parts = []
    parts.append("private" if private else "public")
    if max_age is not None:
        parts.append(f"max-age={int(max_age)}")
    if s_maxage is not None:
        parts.append(f"s-maxage={int(s_maxage)}")
    if stale_while_revalidate is not None:
        parts.append(f"stale-while-revalidate={int(stale_while_revalidate)}")
    if must_revalidate:
        parts.append("must-revalidate")
    return ", ".join(parts)


def etag(value):
    """Return a strong, quoted ETag for bytes or text."""
    raw = value.encode("utf-8") if isinstance(value, str) else bytes(value)
    return '"' + hashlib.sha256(raw).hexdigest() + '"'


def is_not_modified(headers, value):
    """Whether an If-None-Match request header matches this ETag.

    Weak validators (`W/`) are accepted because hosts may compress a stream.
    """
    if headers is None:
        return False
    provided = None
    for name, header in headers.items():
        if str(name).lower() == "if-none-match":
            provided = str(header)
            break
    if not provided:
        return False
    current = value if (isinstance(value, str) and value[:1] == '"' and value[-1:] == '"') else etag(value)
    for candidate in provided.split(","):
        candidate = candidate.strip()
        if candidate.startswith("W/"):
            candidate = candidate[2:].strip()
        if candidate == current or candidate == "*":
            return True
    return False


def revalidate(renderer, entry, context=None, *, request=None, ttl=None, cacheable=False):
    """Return a cached-or-fresh render, enforcing the shell's freshness rules.

    ``ttl`` temporarily overrides the renderer's cache TTL for this call. A
    cacheable shell refuses a request context, which keeps per-user data out of
    a render that may be reused for a different visitor.
    """
    if cacheable and request is not None:
        raise ValueError("A cacheable shell cannot use request data")
    previous = renderer.cache_ttl
    if ttl is not None:
        renderer.cache_ttl = max(0.0, float(ttl))
    try:
        return renderer.render(entry, context, request=request)
    finally:
        renderer.cache_ttl = previous
