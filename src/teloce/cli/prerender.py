"""Export a manifest entry as hydrated static HTML with explicit public data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from teloce.server import Renderer
from teloce.server.document import build_document


def prerender_command(args: Any) -> int:
    """Render an already-built entry; return a useful nonzero status on failure."""
    try:
        root = Path(args.build_dir).resolve()
        output = (root / args.output).resolve()
        output.relative_to(root)
        renderer = Renderer(root)
        data = (
            json.loads(Path(args.data).read_text(encoding="utf-8")) if args.data else {}
        )
        result = renderer.render(args.entry, data)
        document = build_document(root, renderer, result)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(document, encoding="utf-8")
        print(f"Prerendered {args.entry} to {output}")
        return 0
    except (OSError, ValueError, KeyError) as error:
        print(f"Prerender failed: {error}")
        return 1
