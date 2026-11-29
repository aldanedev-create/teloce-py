"""The same PPR page served by Flask through the WSGI adapter.

Run ``python flask_app.py`` (it builds ``dist/`` first). The shell is written
immediately; the activity boundary arrives when its loader returns.
"""

from __future__ import annotations

import argparse

from app import ENTRY, build, load_activity
from flask import Flask, Response

from teloce.adapters.wsgi import STREAM_HEADERS, stream_wsgi

app = Flask(__name__)
renderer = None


@app.get("/")
def index():
    body = stream_wsgi(
        renderer,
        ENTRY,
        {},
        defer={"activity": load_activity},
        timeouts={"activity": 3},
    )
    return Response(body, status=200, headers=dict(body.headers))


def main() -> None:
    global renderer
    parser = argparse.ArgumentParser(description="Run the Flask PPR example")
    parser.add_argument("--build-only", action="store_true", help="Build and exit")
    args = parser.parse_args()
    renderer = build()
    if args.build_only:
        print("Built PPR example with shell:", renderer.entries[ENTRY]["shell"])
        return
    print("Serving http://127.0.0.1:8001/ with headers:", STREAM_HEADERS)
    app.run(host="127.0.0.1", port=8001, threaded=True)


if __name__ == "__main__":
    main()
