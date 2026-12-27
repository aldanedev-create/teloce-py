"""Bare ``teloce/...`` imports in component scripts.

A component can write ``import { http } from "teloce/runtime"`` instead of a relative path such as
``"../../teloce-runtime.js"``. The build knows where the shared runtime lives for each component, so the
specifier is rewritten to the right relative URL. This mirrors how Node resolves a package name.
"""

from __future__ import annotations

import json
import posixpath
import re

# Importable names after ``teloce/``. ``runtime`` is the barrel that re-exports everything.
RUNTIME_MODULES = {
    "runtime": None,
    "network": "network.js",
    "signals": "signals.js",
    "data": "data.js",
    "scheduler": "scheduler.js",
    "table": "table.js",
    "secure": "secure.js",
}

_IMPORT_RE = re.compile(
    r"""(?P<head>\b(?:from|import)\s*\(?\s*)(?P<quote>["'])teloce(?:/(?P<sub>[^"'\s]+))?(?P=quote)"""
)
_UI_IMPORT_RE = re.compile(
    r"""(?m)^\s*import\s*\{(?P<names>[^}]+)\}\s*from\s*(?P<quote>["'])teloce/ui(?P=quote)\s*;?"""
)


def teloce_ui_imports(source: str) -> list[tuple[str, str]]:
    """Return imported component names and their local aliases from ``teloce/ui``."""
    components = []
    for match in _UI_IMPORT_RE.finditer(source):
        for binding in match.group("names").split(","):
            parts = re.split(r"\s+as\s+", binding.strip(), maxsplit=1)
            imported = parts[0].strip()
            local = parts[-1].strip()
            if re.fullmatch(r"[A-Za-z_$][\w$]*", imported) and re.fullmatch(
                r"[A-Za-z_$][\w$]*", local
            ):
                components.append((imported, local))
    return components


def rewrite_teloce_imports(source: str, runtime_import: str) -> str:
    """Rewrite ``"teloce"`` and ``"teloce/<module>"`` specifiers to URLs relative to the importing file.

    ``runtime_import`` is the relative URL of the shared runtime barrel for the component being compiled.
    Unknown module names are left alone (the compiler reports them separately).
    """
    if not runtime_import or "teloce" not in source:
        return source

    def replace(match: re.Match[str]) -> str:
        sub = match.group("sub") or "runtime"
        if sub not in RUNTIME_MODULES:
            return match.group(0)
        filename = RUNTIME_MODULES[sub]
        target = runtime_import if filename is None else posixpath.join(posixpath.dirname(runtime_import), filename)
        return f"{match.group('head')}{json.dumps(target)}"

    return _IMPORT_RE.sub(replace, source)


def unknown_teloce_imports(source: str) -> list[tuple]:
    """Return ``(offset, specifier)`` for ``teloce/<name>`` imports that are not a known module."""
    found = []
    for match in _IMPORT_RE.finditer(source):
        sub = match.group("sub")
        if sub and sub not in RUNTIME_MODULES:
            found.append((match.start(), f"teloce/{sub}"))
    return found
