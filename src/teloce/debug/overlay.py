"""Build errors as data for the in-browser error overlay and the terminal.

``Builder.build`` reports a failed component as ``{"file", "error", "diagnostic"}`` where ``error`` is
``str(exception)``. For compiler failures that string is the ``repr`` of a list of diagnostic dictionaries,
so the message, code and fix suggestions arrive flattened. :func:`normalize_build_errors` recovers that
structure and returns plain JSON-safe dictionaries that the dev server sends to the browser and
:func:`format_build_errors` prints in the terminal.

Line and column numbers are deliberately **not** reported. The compiler's positions are relative to the block
that failed (``<script>`` rows are 0-based, ``<style>`` rows start at that block's first line, most template
errors carry none), so presenting them as ``file:line:col`` or drawing a source excerpt would point at the
wrong line. Where the compiler knows a position it already writes it into the message text.

Nothing here executes build output: the ``repr`` is read back with :func:`ast.literal_eval`, which only
accepts Python literals, and anything else falls back to showing the original text.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

__all__ = [
    "MAX_ERRORS",
    "format_build_errors",
    "normalize_build_errors",
]

#: Most errors reported at once, including the trailing "and N more" entry.
MAX_ERRORS = 20
_MAX_MESSAGE_CHARS = 4000
_MAX_LIST_ITEMS = 10


def _text(value: Any, limit: int = _MAX_MESSAGE_CHARS) -> str:
    result = value if isinstance(value, str) else ("" if value is None else str(value))
    return result if len(result) <= limit else result[:limit] + "\n… (truncated)"


def _text_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [_text(item) for item in value[:_MAX_LIST_ITEMS] if item]


def _diagnostics_from_text(error: str) -> list[dict[str, Any]]:
    """Recover diagnostic dictionaries from ``str(Exception(list_of_dicts))``."""
    stripped = error.strip()
    if stripped[:1] in ("[", "{"):
        try:
            parsed = ast.literal_eval(stripped)
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            parsed = None
        if isinstance(parsed, Mapping):
            parsed = [parsed]
        if isinstance(parsed, list) and parsed and all(isinstance(item, Mapping) for item in parsed):
            return [dict(item) for item in parsed]
    return [{"message": error}]


def _diagnostics_for(entry: Any) -> tuple[Any, list[dict[str, Any]]]:
    """Return ``(file, diagnostics)`` for one ``Builder`` error entry."""
    if not isinstance(entry, Mapping):
        return None, [{"message": str(entry)}]
    structured = entry.get("diagnostic")
    if isinstance(structured, Mapping):
        return entry.get("file"), [dict(structured)]
    if isinstance(structured, list) and structured and all(isinstance(item, Mapping) for item in structured):
        return entry.get("file"), [dict(item) for item in structured]
    return entry.get("file"), _diagnostics_from_text(_text(entry.get("error"), 200_000))


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _display_name(filename: Any, root: Path | None) -> str | None:
    if not filename:
        return None
    name = str(filename)
    if root is not None:
        try:
            resolved = Path(name).resolve()
            if _inside(resolved, root):
                return resolved.relative_to(root).as_posix()
        except (OSError, ValueError):
            pass
    return name


def normalize_build_errors(errors: Iterable[Any], root: str | Path | None = None) -> list[dict[str, Any]]:
    """Turn ``Builder.build()["errors"]`` into JSON-safe records for the overlay.

    Each record has ``file`` (relative to ``root`` when it lives there), ``message``, ``code``,
    ``suggestions`` and ``notes``. See the module docstring for why there is no line or column.
    """
    resolved_root: Path | None = None
    if root is not None:
        try:
            resolved_root = Path(root).resolve()
        except (OSError, ValueError):
            resolved_root = None

    records: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for entry in errors:
        entry_file, diagnostics = _diagnostics_for(entry)
        for diagnostic in diagnostics:
            filename = diagnostic.get("filename") or diagnostic.get("file") or entry_file
            record = {
                "file": _display_name(filename, resolved_root),
                "message": _text(diagnostic.get("message")) or "Build failed",
                "code": _text(diagnostic.get("code"), 40) or None,
                "suggestions": _text_list(diagnostic.get("suggestions")),
                "notes": _text_list(diagnostic.get("notes")),
            }
            identity = (record["file"], record["code"], record["message"])
            if identity in seen:
                continue
            seen.add(identity)
            records.append(record)

    if len(records) > MAX_ERRORS:
        hidden = len(records) - (MAX_ERRORS - 1)
        records = records[: MAX_ERRORS - 1]
        records.append({
            "file": None, "message": f"… and {hidden} more errors. Fix the ones above first; the terminal lists all of them.",
            "code": None, "suggestions": [], "notes": [],
        })
    return records


def format_build_errors(records: Iterable[Mapping[str, Any]]) -> str:
    """Readable plain text for the terminal, from :func:`normalize_build_errors` records."""
    blocks: list[str] = []
    for record in records:
        where = record.get("file") or ""
        code = f" [{record['code']}]" if record.get("code") else ""
        lines = [f"✖ {where}{code}".rstrip() or "✖ error", f"  {record.get('message', '')}"]
        lines.extend(f"  Fix: {suggestion}" for suggestion in record.get("suggestions") or [])
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
