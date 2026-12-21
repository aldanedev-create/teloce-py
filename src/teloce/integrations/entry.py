"""Print the <script> and <link> tags for a compiled entry, from ``manifest.json``.

``main.vel`` compiles to a hashed file in production, and servers that do not know ``.vel`` send it with the wrong
MIME type, so hosts should not hard-code the path. They ask the manifest instead:

    {{ teloce_entry("main") }}                       # Jinja (Flask, FastAPI, Flaxon, ...)
"""

from __future__ import annotations

import html
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any


class SafeHtml(str):
    """A string that template engines (Jinja, Django) treat as already escaped."""

    def __html__(self) -> str:
        return str(self)


def load_manifest(dist: str | Path) -> dict[str, Any]:
    path = Path(dist) / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _url(static_url: str, file: str) -> str:
    return static_url.rstrip("/") + "/" + file.removeprefix("static/")


def entry_tags(
    manifest: dict[str, Any],
    name: str = "main",
    *,
    static_url: str = "/static/",
    dev: bool = False,
    nonce: str | None = None,
) -> SafeHtml:
    """Tags for the entry ``name``. In ``dev`` the literal source URL is used (a dev server aliases it to JavaScript)."""
    entries = manifest.get("entries") or {}
    if name not in entries:
        known = ", ".join(sorted(entries)) or "none"
        raise KeyError(f"No Teloce entry named {name!r} in the manifest (entries: {known})")
    entry = entries[name]
    attr = f' nonce="{html.escape(nonce, quote=True)}"' if nonce else ""
    parts: list[str] = []
    if not dev:
        parts.extend(f'<link rel="stylesheet" href="{html.escape(_url(static_url, css), quote=True)}"{attr}>' for css in entry.get("css", []))
    source = entry["source"] if dev else entry["file"]
    parts.append(f'<script type="module" src="{html.escape(_url(static_url, source), quote=True)}"{attr}></script>')
    return SafeHtml("\n".join(parts))


def jinja_globals(dist: str | Path | dict[str, Any], *, static_url: str = "/static/", dev: bool = False) -> dict[str, Callable[..., SafeHtml]]:
    """``app.jinja_env.globals.update(jinja_globals("dist"))`` adds ``teloce_entry(name)`` to every template."""
    manifest = dist if isinstance(dist, dict) else load_manifest(dist)

    def teloce_entry(name: str = "main", nonce: str | None = None) -> SafeHtml:
        return entry_tags(manifest, name, static_url=static_url, dev=dev, nonce=nonce)

    return {"teloce_entry": teloce_entry}
