"""Top-of-file CSS imports in ``.vel`` files.

    import ./app.css            # scoped to this component (the default)
    import global ./reset.css   # global: applied as written

The path may be quoted or bare, and must be relative (``./`` or ``../``) and end in ``.css``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

__all__ = ["LARGE_SCOPED_IMPORT_BYTES", "StyleImport", "find_style_imports", "resolve_style_import"]

# A scoped import is copied once per importing component, so large files should be imported globally.
LARGE_SCOPED_IMPORT_BYTES = 64 * 1024

_STATEMENT = re.compile(
    r"""^[ \t]*import[ \t]+(?:(?P<global>global)[ \t]+)?"""
    r"""(?P<spec>"[^"\n]*"|'[^'\n]*'|[^\s;"'<>=]+)[ \t]*;?[ \t]*$""",
    re.MULTILINE,
)


@dataclass(frozen=True)
class StyleImport:
    spec: str
    is_global: bool
    line: int


def find_style_imports(source: str, covered: Sequence[tuple[int, int]]) -> list[StyleImport]:
    """Find ``import [global] <path>`` lines that are outside every ``<template>``, ``<script>`` and ``<style>`` block."""
    found: list[StyleImport] = []
    for match in _STATEMENT.finditer(source):
        if any(start <= match.start() < end for start, end in covered):
            continue
        spec = match.group("spec")
        if spec[0] in "\"'":
            spec = spec[1:-1]
        found.append(StyleImport(spec, bool(match.group("global")), source.count("\n", 0, match.start()) + 1))
    return found


def resolve_style_import(spec: str, filename: str) -> tuple[Path | None, str]:
    """Resolve an import against the importing file. Returns ``(path, "")`` or ``(None, error message)``."""
    if not spec.startswith(("./", "../")):
        return None, f'CSS imports must be relative paths starting with "./" or "../" (got "{spec}")'
    if not spec.lower().endswith(".css"):
        return None, f'Only .css files can be imported at the top of a .vel file (got "{spec}")'
    if not filename or filename.startswith("<"):
        return None, f'Cannot resolve CSS import "{spec}" without a file path'
    path = (Path(filename).parent / spec).resolve()
    if not path.is_file():
        return None, f'CSS file not found: "{spec}" (looked for {path})'
    return path, ""
