"""Secret scanning for client-facing source and build inputs.

Browser-delivered code and values embedded into frontend builds are public.
This scanner catches common accidental credentials, redacts matches and never
claims that a clean result proves a project contains no secrets.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from teloce.security.config import SecurityConfig
from teloce.security.suppressions import (
    Suppression,
    find_suppression,
    parse_suppressions,
)

__all__ = ["SecretFinding", "SecretPattern", "redact_secret", "scan_project", "scan_text"]

_IGNORED_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", "dist", "build", ".venv", "venv",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".teloce",
    "xerj-data", "coverage", ".next", ".nuxt", "target",
    "tests", "test", "__tests__", "docs", "benchmarks",
})
_TEXT_EXTENSIONS = frozenset({
    ".vel", ".html", ".htm", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx",
    ".json", ".toml", ".yaml", ".yml", ".env", ".ini", ".cfg", ".conf",
    ".txt", ".xml", ".svg", ".vue", ".svelte", ".py",
})
_PLACEHOLDER_RE = re.compile(
    r"(?:example|placeholder|changeme|change-me|your[_-]|dummy|redacted|replace[_-]?me|\*{3,}|x{6,}|<[^>]+>)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SecretPattern:
    """One compiled secret detection rule."""

    rule: str
    regex: re.Pattern[str]
    severity: str = "high"
    message: str = "Potential secret detected"
    value_group: int = 0


@dataclass
class SecretFinding:
    """A redacted secret finding."""

    rule: str
    file: str
    line: int
    column: int
    severity: str
    message: str
    redacted: str
    fingerprint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "severity": self.severity,
            "message": self.message,
            "redacted": self.redacted,
        }


DEFAULT_PATTERNS: tuple[SecretPattern, ...] = (
    SecretPattern(
        "private-key",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
        "critical",
        "Private key material must never be shipped to the browser",
    ),
    SecretPattern(
        "aws-access-key",
        re.compile(r"\b(?:AKIA|ASIA|AIDA|AROA)[0-9A-Z]{16}\b"),
        "high",
        "Possible AWS access key id",
    ),
    SecretPattern(
        "github-token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,})\b"),
        "high",
        "Possible GitHub access token",
    ),
    SecretPattern(
        "slack-token",
        re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
        "high",
        "Possible Slack token",
    ),
    SecretPattern(
        "google-api-key",
        re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
        "high",
        "Possible Google API key",
    ),
    SecretPattern(
        "stripe-secret",
        re.compile(r"\b(?:sk|rk)_(?:live|test)_[0-9A-Za-z]{16,}\b"),
        "high",
        "Possible Stripe secret key",
    ),
    SecretPattern(
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        "medium",
        "Possible JSON Web Token embedded in client code",
    ),
    SecretPattern(
        "database-url",
        re.compile(
            r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s'\"`]+:[^\s'\"`@]+@[^\s'\"`]+"
        ),
        "high",
        "Database URL with embedded credentials",
    ),
    SecretPattern(
        "generic-secret",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|token|password|passwd|client[_-]?secret|access[_-]?token|auth[_-]?token)\b"
            r"\s*[:=]\s*(['\"])([^'\"\s]{8,})\1"
        ),
        "medium",
        "Hard-coded credential-like value",
        value_group=2,
    ),
)


@dataclass
class SecretScanResult:
    files_scanned: int = 0
    findings: list[SecretFinding] = field(default_factory=list)
    suppressions: list[dict[str, Any]] = field(default_factory=list)
    skipped_binary: int = 0

    @property
    def status(self) -> str:
        if self.findings:
            return "findings"
        return "clean"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "files_scanned": self.files_scanned,
            "findings": [finding.to_dict() for finding in self.findings],
            "suppressions": self.suppressions,
            "skipped_binary": self.skipped_binary,
            "limitations": [
                "Browser-delivered code and values embedded in frontend builds are public.",
                "A clean scan cannot prove that no secret is present.",
            ],
        }


def redact_secret(value: str, *, keep_start: int = 4, keep_end: int = 2) -> str:
    """Return a redacted representation that never contains the full value."""

    text = str(value)
    if len(text) <= keep_start + keep_end + 2:
        return "***"
    return f"{text[:keep_start]}…{text[-keep_end:]}" if keep_end else f"{text[:keep_start]}…"


def _compile_patterns(config: SecurityConfig) -> list[SecretPattern]:
    patterns = list(DEFAULT_PATTERNS)
    for item in config.secret_patterns:
        name = str(item.get("name") or item.get("rule") or "custom")
        pattern = item.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            continue
        flags = re.IGNORECASE if item.get("ignore_case") else 0
        try:
            compiled = re.compile(pattern, flags)
        except re.error:
            continue
        patterns.append(
            SecretPattern(
                name,
                compiled,
                str(item.get("severity") or "high"),
                str(item.get("message") or "Custom secret pattern matched"),
                int(item.get("value_group") or 0),
            )
        )
    return patterns


def _is_placeholder(value: str) -> bool:
    return bool(_PLACEHOLDER_RE.search(value))


def _is_ignored_by_config(value: str, config: SecurityConfig) -> tuple[bool, str | None]:
    for item in config.secret_suppressions:
        pattern = item.get("pattern")
        reason = str(item.get("reason") or "").strip()
        if not pattern or not reason:
            continue
        try:
            if re.search(str(pattern), value):
                return True, reason
        except re.error:
            continue
    return False, None


def scan_text(
    text: str,
    filename: str,
    config: SecurityConfig | None = None,
    *,
    suppressions: list[Suppression] | None = None,
) -> tuple[list[SecretFinding], list[dict[str, Any]]]:
    """Scan one source string and return redacted findings and suppressions."""

    config = config or SecurityConfig()
    if not config.secrets_scan:
        return [], []
    parsed = suppressions if suppressions is not None else parse_suppressions(text, filename)
    patterns = _compile_patterns(config)
    findings: list[SecretFinding] = []
    suppressed: list[dict[str, Any]] = []
    for pattern in patterns:
        for match in pattern.regex.finditer(text):
            value = match.group(pattern.value_group) if pattern.value_group and match.lastindex and match.lastindex >= pattern.value_group else match.group(0)
            if not value:
                continue
            if _is_placeholder(str(value)):
                continue
            start = match.start(pattern.value_group) if pattern.value_group and match.lastindex and match.lastindex >= pattern.value_group else match.start()
            line = text.count("\n", 0, start) + 1
            column = start - text.rfind("\n", 0, start)
            suppression = find_suppression(parsed, "S1005", line)
            if suppression is None:
                ignored, reason = _is_ignored_by_config(str(value), config)
                if ignored:
                    suppression = Suppression(("S1005",), str(reason), line, column, filename, "config")
            if suppression is not None:
                suppressed.append(
                    {
                        "file": filename,
                        "line": line,
                        "column": column,
                        "code": "S1005",
                        "rule": pattern.rule,
                        "reason": suppression.reason,
                    }
                )
                continue
            findings.append(
                SecretFinding(
                    pattern.rule,
                    filename,
                    line,
                    column,
                    pattern.severity,
                    pattern.message,
                    redact_secret(str(value)),
                )
            )
    findings.sort(key=lambda item: (item.line, item.column, item.rule))
    return findings, suppressed


def _candidate_files(root: Path, exclude_paths: set[Path] | None = None) -> list[Path]:
    files: list[Path] = []
    excluded = {path.resolve() for path in (exclude_paths or set())}
    for current, dirs, names in os.walk(root):
        current_path = Path(current).resolve()
        dirs[:] = sorted(
            directory for directory in dirs
            if directory not in _IGNORED_DIRS
            and (current_path / directory).resolve() not in excluded
        )
        if current_path in excluded:
            continue
        for name in sorted(names):
            path = Path(current) / name
            suffix = path.suffix.lower()
            if name.startswith(".env") or suffix in _TEXT_EXTENSIONS:
                files.append(path)
    return files


def scan_project(
    root_dir: str | Path,
    config: SecurityConfig | None = None,
    *,
    extra_files: list[Path] | None = None,
    exclude_paths: list[Path] | None = None,
) -> SecretScanResult:
    """Scan client-facing source files and build inputs under ``root_dir``."""

    config = config or SecurityConfig()
    result = SecretScanResult()
    if not config.secrets_scan:
        return result
    root = Path(root_dir).resolve()
    candidates = _candidate_files(root, set(exclude_paths or []))
    seen = {path.resolve() for path in candidates}
    for path in extra_files or []:
        resolved = Path(path).resolve()
        if resolved not in seen and resolved.is_file():
            seen.add(resolved)
            candidates.append(resolved)
    for path in sorted(candidates):
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw:
            result.skipped_binary += 1
            continue
        if len(raw) > 2_000_000:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        result.files_scanned += 1
        relative = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
        findings, suppressed = scan_text(text, relative, config)
        result.findings.extend(findings)
        result.suppressions.extend(suppressed)
    return result
