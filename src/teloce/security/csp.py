"""Content Security Policy generation and SRI helpers."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from contextlib import suppress
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from teloce.security.config import SecurityConfig

__all__ = [
    "build_csp_policy",
    "collect_csp_inputs",
    "compute_sri",
    "generate_csp_artifact",
]

_SCRIPT_DATA_TYPES = {
    "", "module", "text/javascript", "application/javascript", "text/ecmascript",
    "application/ecmascript",
}


def compute_sri(data: str | bytes, algorithm: str = "sha384") -> str:
    """Return a Subresource Integrity value for bytes/text."""

    if algorithm not in {"sha256", "sha384", "sha512"}:
        raise ValueError("algorithm must be sha256, sha384 or sha512")
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    digest = hashlib.new(algorithm, raw).digest()
    return f"{algorithm}-{base64.b64encode(digest).decode('ascii')}"


class _DocumentScanner(HTMLParser):
    """Collect CSP-relevant facts from emitted HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.scripts: list[str] = []
        self.styles: list[str] = []
        self.inline_handlers: list[tuple[str, str]] = []
        self.inline_style_attributes: list[str] = []
        self.javascript_urls: list[str] = []
        self.external_scripts: list[str] = []
        self.external_styles: list[str] = []
        self.meta_refresh = False
        self._capture: str | None = None
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): (value or "") for name, value in attrs}
        tag = tag.lower()
        for name, value in values.items():
            if name.startswith("on"):
                self.inline_handlers.append((tag, name))
            if name == "style" and value.strip():
                self.inline_style_attributes.append(tag)
            if name in {"href", "src", "action", "formaction", "xlink:href", "poster", "background"}:
                normalized = re.sub(r"[\x00-\x20]+", "", value).lower()
                if normalized.startswith(("javascript:", "vbscript:", "data:text/html")):
                    self.javascript_urls.append(f"{tag}[{name}]")
        if tag == "script":
            src = values.get("src", "").strip()
            if src:
                self.external_scripts.append(src)
            else:
                script_type = values.get("type", "").strip().lower()
                if script_type in _SCRIPT_DATA_TYPES:
                    self._capture = "script"
                    self._buffer = []
        elif tag == "style":
            self._capture = "style"
            self._buffer = []
        elif tag == "link":
            rel = values.get("rel", "").lower().split()
            href = values.get("href", "").strip()
            if (
                href
                and ("stylesheet" in rel or "preload" in rel or "modulepreload" in rel)
                and ("stylesheet" in rel or values.get("as", "").lower() == "style")
            ):
                self.external_styles.append(href)
        elif tag == "meta" and values.get("http-equiv", "").lower() == "refresh":
            self.meta_refresh = True

    def handle_data(self, data: str) -> None:
        if self._capture:
            self._buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._capture == "script" and tag == "script":
            self.scripts.append("".join(self._buffer))
            self._capture = None
            self._buffer = []
        elif self._capture == "style" and tag == "style":
            self.styles.append("".join(self._buffer))
            self._capture = None
            self._buffer = []


def _external_origin(url: str, base: str | None = None) -> str | None:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    if url.startswith("//"):
        scheme = "https"
        if base:
            with suppress(ValueError):
                scheme = urlsplit(base).scheme or scheme
        return f"{scheme}://{url[2:].split('/', 1)[0].lower()}"
    return None


def _hash_inline_style_assignments(out_dir: Path) -> list[str]:
    """Find inline component styles embedded in generated modules."""

    hashes: list[str] = []
    pattern = re.compile(r"(?:const|let|var)\s+__style\s*=\s*(\"(?:[^\"\\]|\\.)*\")")
    for path in sorted(out_dir.rglob("*.js")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for match in pattern.finditer(text):
            try:
                css = json.loads(match.group(1))
            except ValueError:
                continue
            if css:
                hashes.append(f"'sha256-{compute_sri(css, 'sha256').split('-', 1)[1]}'")
    return sorted(set(hashes))


def collect_csp_inputs(out_dir: str | Path) -> dict[str, Any]:
    """Inspect emitted HTML/JS and return inline hashes plus limitations."""

    out = Path(out_dir)
    script_hashes: set[str] = set()
    style_hashes: set[str] = set()
    inline_handlers: list[str] = []
    inline_styles: list[str] = []
    javascript_urls: list[str] = []
    external_scripts: list[str] = []
    external_styles: list[str] = []
    meta_refresh = False
    html_files = sorted(out.rglob("*.html"))
    for path in html_files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        scanner = _DocumentScanner()
        try:
            scanner.feed(text)
            scanner.close()
        except Exception:  # noqa: BLE001 - malformed emitted HTML must not crash a build
            continue
        relative = path.relative_to(out).as_posix()
        for script in scanner.scripts:
            if script.strip():
                digest = compute_sri(script, "sha256").split("-", 1)[1]
                script_hashes.add(f"'sha256-{digest}'")
        for style in scanner.styles:
            if style.strip():
                digest = compute_sri(style, "sha256").split("-", 1)[1]
                style_hashes.add(f"'sha256-{digest}'")
        for tag, attribute in scanner.inline_handlers:
            inline_handlers.append(f"{relative}: <{tag} {attribute}>")
        for tag in scanner.inline_style_attributes:
            inline_styles.append(f"{relative}: <{tag} style>")
        for location in scanner.javascript_urls:
            javascript_urls.append(f"{relative}: {location}")
        external_scripts.extend(scanner.external_scripts)
        external_styles.extend(scanner.external_styles)
        meta_refresh = meta_refresh or scanner.meta_refresh
    style_hashes.update(_hash_inline_style_assignments(out))
    limitations: list[dict[str, str]] = []
    if inline_handlers:
        limitations.append({
            "code": "CSP_INLINE_EVENT_HANDLERS",
            "message": "Inline event handler attributes cannot be hashed; move them to Teloce @event directives or add 'unsafe-inline' manually.",
            "examples": "; ".join(inline_handlers[:5]),
        })
    if javascript_urls:
        limitations.append({
            "code": "CSP_JAVASCRIPT_URL",
            "message": "javascript:/vbscript: URLs are blocked by this policy; remove them from emitted HTML.",
            "examples": "; ".join(javascript_urls[:5]),
        })
    if inline_styles:
        limitations.append({
            "code": "CSP_INLINE_STYLE_ATTRIBUTES",
            "message": "Inline style attributes require 'unsafe-inline' for style-src-attr; move styles to stylesheets or accept this limitation.",
            "examples": "; ".join(inline_styles[:5]),
        })
    if meta_refresh:
        limitations.append({
            "code": "CSP_META_REFRESH",
            "message": "meta refresh navigation is not controlled by CSP; prefer server redirects or safeRedirect().",
            "examples": "",
        })
    # Inline event handlers and javascript: URLs are real blockers; the others
    # are informational deployment limitations.
    blocking = bool(inline_handlers or javascript_urls)
    return {
        "script_hashes": sorted(script_hashes),
        "style_hashes": sorted(style_hashes),
        "external_scripts": sorted(set(external_scripts)),
        "external_styles": sorted(set(external_styles)),
        "limitations": limitations,
        "blocking": blocking,
        "html_files": len(html_files),
    }


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value).strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def build_csp_policy(
    config: SecurityConfig | dict[str, Any] | None = None,
    *,
    script_hashes: list[str] | tuple[str, ...] = (),
    style_hashes: list[str] | tuple[str, ...] = (),
    nonce: str | None = None,
) -> dict[str, Any]:
    """Build a strict-by-default CSP and return its JSON-ready description."""

    config = SecurityConfig.from_mapping(config)
    if nonce is not None:
        token = str(nonce)
        if not token or any(character in token for character in '<>"&\n\r\t '):
            raise ValueError("CSP nonce contains unsafe characters")

    extra = list(config.csp_extra_origins)

    def values(base: list[str], extra_origins: bool = True, hashes: list[str] | tuple[str, ...] = (), with_nonce: bool = False) -> list[str]:
        merged = list(base)
        if extra_origins:
            merged.extend(extra)
        merged.extend(hashes)
        if with_nonce and nonce is not None:
            merged.append(f"'nonce-{token}'")
        return _unique(merged)

    directives: dict[str, list[str]] = {
        "default-src": ["'self'"],
        "script-src": values(config.csp_script_src, True, script_hashes, True),
        "style-src": values(config.csp_style_src, True, style_hashes, True),
        "img-src": values(config.csp_img_src, True),
        "connect-src": values(config.csp_connect_src, True),
        "font-src": values(config.csp_font_src, True),
        "media-src": values(config.csp_media_src, True),
        "frame-src": values(config.csp_frame_src, True),
        "object-src": ["'none'"],
        "base-uri": ["'self'"],
        "frame-ancestors": [config.frame_ancestors or "'none'"],
        "form-action": ["'self'"],
    }
    for name, value in config.csp_extra_directives.items():
        if isinstance(value, (list, tuple)):
            directives[name] = _unique([str(item) for item in value])
        else:
            directives[name] = [str(value)]
    for name, items in directives.items():
        if any(
            token == "'unsafe-eval'"
            for item in items
            for token in str(item).split()
        ):
            raise ValueError(f"Refusing to generate a CSP with 'unsafe-eval' in {name}")
    policy = "; ".join(
        f"{name} {' '.join(items)}" for name, items in directives.items() if items
    )
    limitations: list[dict[str, str]] = []
    if any("'unsafe-inline'" in items for items in directives.values()):
        limitations.append({
            "code": "CSP_UNSAFE_INLINE_CONFIGURED",
            "message": "The policy includes 'unsafe-inline' because configuration requested it.",
            "examples": "",
        })
    return {
        "policy": policy,
        "directives": directives,
        "hashes": {"script-src": list(script_hashes), "style-src": list(style_hashes)},
        "nonce_supported": True,
        "nonce": token if nonce is not None else None,
        "report_only": bool(config.csp_report_only),
        "header": "Content-Security-Policy-Report-Only" if config.csp_report_only else "Content-Security-Policy",
        "verified": False,
        "limitations": limitations,
    }


def generate_csp_artifact(
    out_dir: str | Path,
    config: SecurityConfig | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Collect inline hashes and build the CSP artifact for a build directory."""

    config = SecurityConfig.from_mapping(config)
    inputs = collect_csp_inputs(out_dir)
    artifact = build_csp_policy(
        config,
        script_hashes=inputs["script_hashes"],
        style_hashes=inputs["style_hashes"],
    )
    limitations = list(artifact["limitations"]) + list(inputs["limitations"])
    if inputs["external_scripts"] or inputs["external_styles"]:
        script_src = " ".join(artifact["directives"]["script-src"])
        style_src = " ".join(artifact["directives"]["style-src"])
        for url in inputs["external_scripts"]:
            origin = _external_origin(url)
            if origin and origin not in script_src:
                limitations.append({
                    "code": "CSP_EXTERNAL_SCRIPT_ORIGIN",
                    "message": f"External script origin {origin} is not in script-src; add it to csp.extra_origins if this is expected.",
                    "examples": url,
                })
        for url in inputs["external_styles"]:
            origin = _external_origin(url)
            if origin and origin not in style_src:
                limitations.append({
                    "code": "CSP_EXTERNAL_STYLE_ORIGIN",
                    "message": f"External style origin {origin} is not in style-src; add it to csp.extra_origins if this is expected.",
                    "examples": url,
                })
    artifact["limitations"] = limitations
    artifact["blocking"] = bool(inputs["blocking"])
    artifact["external_resources"] = {
        "scripts": inputs["external_scripts"],
        "styles": inputs["external_styles"],
    }
    artifact["inline_hashes"] = {
        "script-src": inputs["script_hashes"],
        "style-src": inputs["style_hashes"],
    }
    return artifact
