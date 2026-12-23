"""Security helpers for Teloce applications.

This package contains build-time security diagnostics support, server-side
request helpers (safe redirects and CSRF), Content Security Policy and
Subresource Integrity generation, security headers and a client-source secret
scanner. Browser helpers live in ``teloce/secure`` (``src/teloce/runtime/secure.js``).
"""

from __future__ import annotations

from teloce.security.config import (
    SecurityConfig,
    load_security_config,
    security_config_from_options,
)
from teloce.security.csp import (
    build_csp_policy,
    collect_csp_inputs,
    compute_sri,
    generate_csp_artifact,
)
from teloce.security.csrf import (
    SAFE_METHODS,
    csrf_cookie_settings,
    csrf_token,
    extract_csrf_token,
    validate_csrf,
    verify_csrf,
)
from teloce.security.headers import format_headers_file, security_headers
from teloce.security.report import apply_integrity_to_manifest, generate_security_report
from teloce.security.secrets import (
    SecretFinding,
    SecretPattern,
    redact_secret,
    scan_project,
    scan_text,
)
from teloce.security.suppressions import (
    Suppression,
    find_suppression,
    parse_suppressions,
)
from teloce.security.urls import safe_next_url

__all__ = [
    "SAFE_METHODS",
    "SecretFinding",
    "SecretPattern",
    "SecurityConfig",
    "Suppression",
    "apply_integrity_to_manifest",
    "build_csp_policy",
    "collect_csp_inputs",
    "compute_sri",
    "csrf_cookie_settings",
    "csrf_token",
    "extract_csrf_token",
    "find_suppression",
    "format_headers_file",
    "generate_csp_artifact",
    "generate_security_report",
    "load_security_config",
    "parse_suppressions",
    "redact_secret",
    "safe_next_url",
    "scan_project",
    "scan_text",
    "security_config_from_options",
    "security_headers",
    "validate_csrf",
    "verify_csrf",
]
