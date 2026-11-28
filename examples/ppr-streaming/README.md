# Partial Prerendering example

Build and serve a page whose shell is flushed immediately and whose activity
feed arrives after a deliberate delay.

```bash
python app.py --build-only   # build dist/ and write the static shell
python app.py                # serve on http://127.0.0.1:8000/ (ASGI, uvicorn)
python flask_app.py          # the same page through Flask on :8001 (WSGI)
```

`app.py` uses the dependency-free ASGI adapter; `flask_app.py` serves the same
entry through `teloce.adapters.wsgi.stream_wsgi()`. In both cases the shell is
written at once and the activity boundary follows about 0.75 s later, so
`curl -N http://127.0.0.1:8001/` shows the fallback before the data.

The build writes `dist/ui/App.shell.html` and records its path and the
boundary ids in `dist/manifest.json`. A host can serve that shell from a CDN
and render only the `<Defer>` regions per request with `Renderer.stream()`.
