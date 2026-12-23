# Flask

The recommended Flask host compiles once before starting:

```python
from pathlib import Path
from flask import Flask, render_template
from teloce.build import build_project

ROOT = Path(__file__).parent
app = Flask(__name__, static_folder=str(ROOT / "dist" / "static"))

@app.get("/")
def index(): return render_template("index.html")

if __name__ == "__main__":
    build_project(ROOT, options={"dev": True})
    app.run(debug=True)
```

See [Flask chat](../examples/flask-chat).

## Template shell

```html
<!doctype html>
<html lang="en"><body>
  <div id="app"></div>
  <script type="module">
    import { mount } from "{{ url_for('static', filename='js/App.js') }}";
    mount("#app");
  </script>
</body></html>
```

The Flask static folder points at generated output, so the browser receives
`App.js` after `build_project` has run. Flask routes should return JSON for
component requests and should enforce authentication, validation, CSRF policy,
and authorization.

Teloce provides framework-neutral helpers for that wiring:

```python
from teloce.security import security_headers, validate_csrf

@app.after_request
def add_security_headers(response):
    for name, value in security_headers().items():
        response.headers.setdefault(name, value)
    return response
```

See [CSRF protection](security/csrf.md) and
[Framework integration](security/framework-integration.md) for the complete
Flask example, and the runnable [`examples/security`](../examples/security/README.md)
project.

## Development and deployment

Use `python app.py` for the compact example workflow. For a release, run
`teloce build --out-dir dist --hash-assets --bundle` in CI and run Flask behind
a production WSGI server or reverse proxy. Do not use Flask's debug server as
the production server.
