"""Security configuration loading.

Teloce projects already use ``teloce.config.json``. Security settings can live
there under ``"security"`` or in ``pyproject.toml`` under
``[tool.teloce.security]``. Programmatic options passed to ``Compiler`` or
``Builder`` win over both.
"""

from __future__ import annotations

import json
import re
from contextlib import suppress
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

__all__ = ["SecurityConfig", "load_security_config", "security_config_from_options"]

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None


@dataclass
class SecurityConfig:
    """Compiler and build security settings."""

    strict: bool = False
    secrets_scan: bool = True
    secret_patterns: list[dict[str, Any]] = field(default_factory=list)
    secret_suppressions: list[dict[str, Any]] = field(default_factory=list)
    csp_enabled: bool = True
    csp_report_only: bool = False
    csp_script_src: list[str] = field(default_factory=lambda: ["'self'"])
    csp_style_src: list[str] = field(default_factory=lambda: ["'self'"])
    csp_img_src: list[str] = field(default_factory=lambda: ["'self'", "data:"])
    csp_connect_src: list[str] = field(default_factory=lambda: ["'self'"])
    csp_font_src: list[str] = field(default_factory=lambda: ["'self'"])
    csp_media_src: list[str] = field(default_factory=lambda: ["'self'"])
    csp_frame_src: list[str] = field(default_factory=lambda: ["'self'"])
    csp_extra_directives: dict[str, str] = field(default_factory=dict)
    csp_extra_origins: list[str] = field(default_factory=list)
    hsts: bool = False
    hsts_max_age: int = 31536000
    hsts_include_subdomains: bool = True
    hsts_preload: bool = False
    referrer_policy: str = "strict-origin-when-cross-origin"
    permissions_policy: str = "camera=(), microphone=(), geolocation=()"
    x_content_type_options: str = "nosniff"
    frame_ancestors: str = "'none'"
    integrity: bool = True
    csrf_header_name: str = "X-CSRFToken"
    csrf_cookie_name: str = "csrftoken"
    csrf_cookie_secure: bool = True
    csrf_cookie_httponly: bool = False
    csrf_cookie_samesite: str = "Lax"

    @classmethod
    def from_mapping(cls, raw: Any) -> SecurityConfig:
        """Build a config from a nested mapping, tolerating partial input."""

        if isinstance(raw, cls):
            return raw
        mapping: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
        config = cls()

        def pick(source: dict[str, Any], key: str, default: Any) -> Any:
            return source.get(key, default)

        config.strict = bool(mapping.get("strict", False))
        secrets_raw = mapping.get("secrets")
        secrets: dict[str, Any] = secrets_raw if isinstance(secrets_raw, dict) else {}
        config.secrets_scan = bool(pick(secrets, "scan", mapping.get("secrets_scan", True)))
        patterns = pick(secrets, "patterns", mapping.get("secret_patterns", []))
        if isinstance(patterns, list):
            config.secret_patterns = [dict(item) for item in patterns if isinstance(item, dict)]
        suppressions = pick(secrets, "suppressions", mapping.get("secret_suppressions", []))
        if isinstance(suppressions, list):
            config.secret_suppressions = [
                dict(item) for item in suppressions if isinstance(item, dict)
            ]

        csp_raw = mapping.get("csp")
        csp: dict[str, Any] = csp_raw if isinstance(csp_raw, dict) else {}
        if csp:
            config.csp_enabled = bool(pick(csp, "enabled", True))
            config.csp_report_only = bool(pick(csp, "report_only", False))
            for key, attr in (
                ("script_src", "csp_script_src"),
                ("style_src", "csp_style_src"),
                ("img_src", "csp_img_src"),
                ("connect_src", "csp_connect_src"),
                ("font_src", "csp_font_src"),
                ("media_src", "csp_media_src"),
                ("frame_src", "csp_frame_src"),
            ):
                if isinstance(csp.get(key), list):
                    setattr(config, attr, [str(item) for item in csp[key]])
            if isinstance(csp.get("extra_directives"), dict):
                config.csp_extra_directives = {
                    str(key): str(value) for key, value in csp["extra_directives"].items()
                }
            if isinstance(csp.get("extra_origins"), list):
                config.csp_extra_origins = [str(item) for item in csp["extra_origins"]]
        elif "csp_enabled" in mapping:
            config.csp_enabled = bool(mapping["csp_enabled"])

        headers_raw = mapping.get("headers")
        headers: dict[str, Any] = headers_raw if isinstance(headers_raw, dict) else {}
        config.hsts = bool(pick(headers, "hsts", mapping.get("hsts", False)))
        for key, attr, kind in (
            ("hsts_max_age", "hsts_max_age", int),
            ("hsts_include_subdomains", "hsts_include_subdomains", bool),
            ("hsts_preload", "hsts_preload", bool),
            ("referrer_policy", "referrer_policy", str),
            ("permissions_policy", "permissions_policy", str),
            ("x_content_type_options", "x_content_type_options", str),
            ("frame_ancestors", "frame_ancestors", str),
        ):
            if key in headers:
                with suppress(TypeError, ValueError):
                    setattr(config, attr, kind(headers[key]))
            elif key in mapping and attr != "frame_ancestors":
                with suppress(TypeError, ValueError):
                    setattr(config, attr, kind(mapping[key]))
        if "frame_ancestors" in mapping:
            config.frame_ancestors = str(mapping["frame_ancestors"])

        config.integrity = bool(mapping.get("integrity", True))
        csrf_raw = mapping.get("csrf")
        csrf: dict[str, Any] = csrf_raw if isinstance(csrf_raw, dict) else {}
        if csrf:
            if "header_name" in csrf:
                config.csrf_header_name = str(csrf["header_name"])
            if "cookie_name" in csrf:
                config.csrf_cookie_name = str(csrf["cookie_name"])
            if "cookie_secure" in csrf:
                config.csrf_cookie_secure = bool(csrf["cookie_secure"])
            if "cookie_httponly" in csrf:
                config.csrf_cookie_httponly = bool(csrf["cookie_httponly"])
            if "cookie_samesite" in csrf:
                config.csrf_cookie_samesite = str(csrf["cookie_samesite"])
        return config

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _parse_toml_value(raw: str) -> Any:
    text = raw.strip()
    if not text:
        return ""
    if text.startswith(("'", '"')):
        if text[0] == "'" and text.endswith("'"):
            return text[1:-1]
        if text[0] == '"' and text.endswith('"'):
            try:
                return json.loads(text)
            except ValueError:
                return text[1:-1]
    lowered = text.lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        parts: list[str] = []
        current = ""
        quote = ""
        for character in inner:
            if quote:
                current += character
                if character == quote:
                    quote = ""
            elif character in "'\"":
                quote = character
                current += character
            elif character == ",":
                parts.append(current.strip())
                current = ""
            else:
                current += character
        if current.strip():
            parts.append(current.strip())
        return [_parse_toml_value(part) for part in parts]
    return text


def _load_security_toml(path: Path) -> dict[str, Any]:
    """Read ``[tool.teloce.security]`` from a pyproject.toml file."""

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    if tomllib is not None:
        try:
            data = tomllib.loads(text)
        except (ValueError, TypeError):
            return {}
        tool = data.get("tool")
        if isinstance(tool, dict):
            teloce = tool.get("teloce")
            if isinstance(teloce, dict) and isinstance(teloce.get("security"), dict):
                return dict(teloce["security"])
        return {}
    # Minimal fallback for Python 3.10: only nested tables and scalar/list keys.
    root: dict[str, Any] = {}
    current: dict[str, Any] = root
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            name = stripped[1:-1].strip()
            if not name.startswith("tool.teloce.security"):
                current = {}
                continue
            parts = name.split(".")[3:]
            current = root
            for part in parts:
                current = current.setdefault(part, {})
            continue
        if "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        if current is not root:
            current[key.strip()] = _parse_toml_value(value)
    return root


def _load_json_security(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if isinstance(data, dict) and isinstance(data.get("security"), dict):
        return dict(data["security"])
    return {}


def load_security_config(
    root_dir: str | Path | None = None,
    overrides: Any = None,
    *,
    config_file: str | Path | None = None,
) -> SecurityConfig:
    """Load security settings from project files and explicit overrides."""

    if isinstance(overrides, SecurityConfig):
        return overrides
    merged: dict[str, Any] = {}
    root = Path(root_dir) if root_dir is not None else None
    if root is not None:
        pyproject = root / "pyproject.toml"
        if pyproject.is_file():
            merged = _deep_merge(merged, _load_security_toml(pyproject))
        project_config = Path(config_file) if config_file is not None else root / "teloce.config.json"
        if project_config.is_file():
            if project_config.suffix.lower() == ".toml":
                merged = _deep_merge(merged, _load_security_toml(project_config))
            else:
                merged = _deep_merge(merged, _load_json_security(project_config))
    elif config_file is not None:
        path = Path(config_file)
        if path.suffix.lower() == ".toml":
            merged = _deep_merge(merged, _load_security_toml(path))
        else:
            merged = _deep_merge(merged, _load_json_security(path))
    if isinstance(overrides, dict):
        merged = _deep_merge(merged, overrides)
    return SecurityConfig.from_mapping(merged)


def security_config_from_options(options: dict[str, Any] | None) -> SecurityConfig:
    """Resolve compiler options without reading project files."""

    options = options or {}
    raw = options.get("security")
    if isinstance(raw, SecurityConfig):
        config = SecurityConfig.from_mapping(raw.to_dict())
    else:
        config = SecurityConfig.from_mapping(raw if isinstance(raw, dict) else {})
    if options.get("security_strict"):
        config.strict = True
    return config
