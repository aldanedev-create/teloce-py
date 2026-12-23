"""Build-time security report orchestration.

Generates ``security-report.json`` data together with CSP and security header
artifacts, and computes Subresource Integrity metadata for emitted assets.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from teloce.security.config import SecurityConfig
from teloce.security.csp import compute_sri, generate_csp_artifact
from teloce.security.headers import format_headers_file, security_headers
from teloce.security.secrets import scan_project

__all__ = ["apply_integrity_to_manifest", "generate_security_report"]

_SOURCE_EXTENSIONS = frozenset({".vel", ".html", ".htm", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"})
_INTEGRITY_EXTENSIONS = frozenset({".js", ".mjs", ".cjs", ".css"})
_SKIPPED_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", "dist", "build", ".venv", "venv",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".teloce",
    "xerj-data", "coverage", ".next", ".nuxt", "target",
    "tests", "test", "__tests__", "docs", "benchmarks",
})


def _iter_source_files(root: Path, out_dir: Path | None) -> list[Path]:
    files: list[Path] = []
    excluded = out_dir.resolve() if out_dir is not None else None
    for current, dirs, names in os.walk(root):
        current_path = Path(current).resolve()
        dirs[:] = sorted(
            directory for directory in dirs
            if directory not in _SKIPPED_DIRS
            and (current_path / directory).resolve() != excluded
        )
        if excluded is not None and current_path == excluded:
            continue
        for name in sorted(names):
            path = Path(current) / name
            if path.suffix.lower() in _SOURCE_EXTENSIONS:
                files.append(path)
    return files


def _integrity_assets(out_dir: Path) -> dict[str, dict[str, Any]]:
    assets: dict[str, dict[str, Any]] = {}
    for path in sorted(out_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in _INTEGRITY_EXTENSIONS:
            continue
        relative = path.relative_to(out_dir).as_posix()
        raw = path.read_bytes()
        assets[relative] = {
            "algorithm": "sha384",
            "integrity": compute_sri(raw, "sha384"),
            "bytes": len(raw),
        }
    return assets


def apply_integrity_to_manifest(
    manifest: dict[str, Any], assets: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Attach SHA-384 SRI metadata to manifest entries without removing fields."""

    if not assets:
        return manifest
    manifest["integrity"] = assets
    for file_entry in manifest.get("files", []) or []:
        output = file_entry.get("output")
        if isinstance(output, str) and output in assets:
            file_entry["integrity"] = assets[output]["integrity"]
    entries = manifest.get("entries")
    if isinstance(entries, dict):
        for entry in entries.values():
            if not isinstance(entry, dict):
                continue
            output = entry.get("file")
            if isinstance(output, str) and output in assets:
                entry["integrity"] = assets[output]["integrity"]
    return manifest


def generate_security_report(
    root_dir: str | Path,
    out_dir: str | Path,
    config: SecurityConfig | dict[str, Any] | None = None,
    *,
    results: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze project sources and build artifacts, writing CSP/header files."""

    from teloce.compiler.security import SECURITY_CODES, analyze_source

    resolved = SecurityConfig.from_mapping(config)
    root = Path(root_dir).resolve()
    out = Path(out_dir).resolve()
    source_files = _iter_source_files(root, out)

    findings: list[dict[str, Any]] = []
    suppressed: list[dict[str, Any]] = []
    for path in source_files:
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        relative = path.relative_to(root).as_posix()
        try:
            file_findings, used = analyze_source(source, relative, resolved)
        except Exception:  # noqa: BLE001 - one bad source must not abort the report
            continue
        for finding in file_findings:
            entry = finding.to_dict()
            entry["file"] = relative
            entry["severity"] = "error" if resolved.strict else "warning"
            entry["description"] = SECURITY_CODES.get(finding.code, "Security diagnostic")
            findings.append(entry)
        for item in used:
            entry = item.to_dict()
            entry["file"] = relative
            suppressed.append(entry)

    findings.sort(key=lambda item: (str(item.get("file", "")), item.get("line") or 0, item.get("code", "")))
    suppressed.sort(key=lambda item: (str(item.get("file", "")), item.get("line") or 0))

    secret_result = scan_project(root, resolved, exclude_paths=[out])
    secrets_section = secret_result.to_dict()
    secrets_section["status"] = "findings" if secret_result.findings else "clean"

    assets = _integrity_assets(out) if resolved.integrity else {}
    integrity_section: dict[str, Any] = {
        "status": "generated" if resolved.integrity else "skipped",
        "algorithm": "sha384",
        "count": len(assets),
        "assets": assets,
    }

    csp_section: dict[str, Any]
    headers: dict[str, str] = {}
    csp_output: str | None = None
    if resolved.csp_enabled:
        artifact = generate_csp_artifact(out, resolved)
        csp_dir = out / "security"
        csp_dir.mkdir(parents=True, exist_ok=True)
        csp_path = csp_dir / "csp.json"
        csp_path.write_text(
            json.dumps(artifact, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
        csp_output = csp_path.relative_to(out).as_posix()
        csp_section = {
            "status": "generated",
            "policy": artifact["policy"],
            "report_only": artifact["report_only"],
            "header": artifact["header"],
            "verified": False,
            "blocking": artifact.get("blocking", False),
            "limitations": artifact.get("limitations", []),
            "inline_hashes": artifact.get("inline_hashes", {}),
            "external_resources": artifact.get("external_resources", {}),
            "output": csp_output,
        }
        headers = security_headers(resolved, csp=artifact["policy"])
    else:
        csp_section = {
            "status": "disabled",
            "policy": "",
            "report_only": False,
            "verified": False,
            "limitations": [],
            "output": None,
        }
        headers = security_headers(resolved)

    headers_path = out / "_headers"
    headers_path.write_text(format_headers_file(headers), encoding="utf-8")

    outputs: dict[str, Any] = {
        "report": "security-report.json",
        "headers": "_headers",
        "csp": csp_output,
        "manifest": "manifest.json",
    }

    error_count = len(findings) if resolved.strict else 0
    warning_count = 0 if resolved.strict else len(findings)
    report: dict[str, Any] = {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "strict": bool(resolved.strict),
        "files_scanned": len(source_files),
        "diagnostics": {
            "errors": error_count,
            "warnings": warning_count,
            "suppressed": len(suppressed),
            "findings": findings,
            "suppressed_findings": suppressed,
        },
        "secrets": secrets_section,
        "integrity": integrity_section,
        "csp": csp_section,
        "headers": {
            "output": "_headers",
            "names": sorted(headers.keys()),
            "values": headers,
        },
        "outputs": outputs,
        "limitations": [
            "A clean security report does not prove an application is secure; it records automated checks and known limitations.",
            "The generated Content Security Policy is a recommendation and is not verified in a real browser by this build.",
            "Secret scanning is pattern-based and only catches known formats; browser-delivered values are public.",
            "Frontend diagnostics cannot enforce backend authorization, authentication or server-side CSRF validation.",
        ],
    }
    if results is not None:
        results["integrity"] = assets
        results["security_report_data"] = report
    return report
