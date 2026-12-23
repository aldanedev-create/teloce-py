"""HTTP security header helpers for Python web frameworks."""

from __future__ import annotations

from typing import Any

from teloce.security.config import SecurityConfig
from teloce.security.csp import build_csp_policy

__all__ = ["format_headers_file", "security_headers"]


def _hsts_value(config: SecurityConfig) -> str:
    parts = [f"max-age={int(config.hsts_max_age)}"]
    if config.hsts_include_subdomains:
        parts.append("includeSubDomains")
    if config.hsts_preload:
        parts.append("preload")
    return "; ".join(parts)


def security_headers(
    config: SecurityConfig | dict[str, Any] | None = None,
    *,
    csp: str | None = None,
    nonce: str | None = None,
    script_hashes: list[str] | tuple[str, ...] = (),
    style_hashes: list[str] | tuple[str, ...] = (),
    hsts: bool | None = None,
) -> dict[str, str]:
    """Return recommended HTTP security headers as a plain dict.

    HSTS is only emitted when explicitly enabled in configuration or with
    ``hsts=True``. Apply it only to HTTPS deployments.
    """

    resolved = SecurityConfig.from_mapping(config)
    headers: dict[str, str] = {
        "X-Content-Type-Options": resolved.x_content_type_options,
        "Referrer-Policy": resolved.referrer_policy,
        "Permissions-Policy": resolved.permissions_policy,
    }
    if csp is not None:
        policy = str(csp)
    elif resolved.csp_enabled:
        artifact = build_csp_policy(
            resolved,
            script_hashes=script_hashes,
            style_hashes=style_hashes,
            nonce=nonce,
        )
        policy = artifact["policy"]
    else:
        policy = ""
    if policy:
        header_name = (
            "Content-Security-Policy-Report-Only"
            if resolved.csp_report_only
            else "Content-Security-Policy"
        )
        headers[header_name] = policy
    if hsts is True or (hsts is None and resolved.hsts):
        headers["Strict-Transport-Security"] = _hsts_value(resolved)
    return headers


def format_headers_file(headers: dict[str, str], path: str = "/*") -> str:
    """Format headers for Netlify/Cloudflare ``_headers`` files."""

    lines = [path]
    for name, value in headers.items():
        lines.append(f"  {name}: {value}")
    return "\n".join(lines) + "\n"
