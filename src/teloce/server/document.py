"""Build a complete HTML document around a rendered Teloce entry.

Hosts that stream a shell need the same head/CSS/root/hydrate glue that
``teloce prerender`` has always written inline. Keeping it here gives them a
reusable, CSP-aware builder without changing the CLI's output bytes.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - import cycle avoidance
    from teloce.server.renderer import RenderResult


def css_links(paths):
    """Stylesheet tags for a sequence of build-relative CSS paths."""
    return "".join(
        f'<link rel="stylesheet" href="/{html.escape(str(path), quote=True)}">'
        for path in paths
    )


def csp_attribute(nonce):
    """A CSP nonce attribute, or the empty string.

    A nonce is a host-owned token, never data: refuse characters that could
    break out of the attribute.
    """
    if nonce is None:
        return ""
    text = str(nonce)
    if any(character in text for character in '<>"&'):
        raise ValueError("CSP nonce contains unsafe characters")
    return f' nonce="{html.escape(text, quote=True)}"'


def hydrate_script(client_url, props_json, target="#app", *, nonce=None):
    """The fixed hydration module import and call.

    ``props_json`` must already come from :func:`teloce.server.props_json`,
    which escapes characters that could close the script element.
    """
    script_url = json.dumps(client_url).replace("<", "\\u003c")
    return (
        '<script type="module"'
        + csp_attribute(nonce)
        + ">import { hydrate } from "
        + script_url
        + ";hydrate("
        + json.dumps(target).replace("<", "\\u003c")
        + ","
        + props_json
        + ");</script>"
    )


def collect_styles(renderer):
    """Sorted, de-duplicated CSS outputs declared in the build manifest."""
    return sorted(
        {
            item.get("output", "")
            for item in renderer.manifest.get("files", [])
            if str(item.get("output", "")).endswith(".css")
        }
    )


def build_document(
    build_dir, renderer, result: RenderResult, *, head=(), nonce=None, csp_nonce=None
):
    """Return the full document for one rendered entry.

    The default arguments reproduce the historical ``teloce prerender`` bytes
    exactly. ``head`` prepends host-owned tags inside ``<head>`` and ``nonce``
    is applied to the hydrate module script.
    """
    del build_dir  # The renderer already resolved its build root.
    entry = result.entry or result_css_key(renderer, result)
    client = renderer.entries[entry]["client"]
    css = css_links(collect_styles(renderer))
    nonce = nonce if nonce is not None else (csp_nonce or result.csp_nonce)
    extra_head = "".join(head)
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        + extra_head
        + css
        + '</head><body><div id="app" data-teloce-ssr="1">'
        + result.html
        + "</div>"
        + hydrate_script("/" + client, result.props_json, nonce=nonce)
        + "</body></html>"
    )


def result_css_key(renderer, result):
    """Find the manifest entry a render result came from.

    A result does not carry its entry name, so a single-entry build resolves
    directly. A multi-entry build must pass the explicit key through
    ``result.entry`` when it is available.
    """
    entry = getattr(result, "entry", None)
    if entry and entry in renderer.entries:
        return entry
    entries = [
        name
        for name, item in renderer.entries.items()
        if isinstance(item, dict) and "client" in item
    ]
    if len(entries) == 1:
        return entries[0]
    raise ValueError("Multiple SSR entries: pass the entry on the render result")


def ppr_bootstrap_script(client_url, props_json, *, nonce=None, target="#app"):
    """The shell's fixed bootstrap: start swaps, adopt early payloads, hydrate.

    This is the only script PPR adds to the shell. It is a fixed module, so a
    CSP nonce on it is safe; no loader data is interpolated into it.
    """
    from teloce.server import props_json as safe_props

    script_url = json.dumps(client_url).replace("<", "\\u003c")
    boundary_url = json.dumps("/boundaries.js").replace("<", "\\u003c")
    return (
        '<script type="module"'
        + csp_attribute(nonce)
        + ">import { startBoundaries, __teloceAdoptBoundaries } from "
        + boundary_url
        + ";import { hydrate } from "
        + script_url
        + ";startBoundaries();__teloceAdoptBoundaries(document.querySelector("
        + json.dumps(target)
        + "));hydrate("
        + json.dumps(target).replace("<", "\\u003c")
        + ","
        + (props_json if props_json else safe_props({}))
        + ");</script>"
    )


def build_stream_document(build_dir, renderer, result, *, head=(), nonce=None):
    """Shell document for a streamed page, with a PPR bootstrap script."""
    del build_dir
    entry = result.entry or result_css_key(renderer, result)
    client = renderer.entries[entry]["client"]
    nonce = nonce if nonce is not None else result.csp_nonce
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        + "".join(head)
        + css_links(collect_styles(renderer))
        + '</head><body><div id="app" data-teloce-ssr="1">'
        + result.html
        + "</div>"
        + ppr_bootstrap_script("/" + client, result.props_json, nonce=nonce)
        + "</body></html>"
    )
