# Flask YouTube SSR library

A small Flask application that stores approved YouTube links in memory and
renders the video library with Teloce SSR before hydration.

Install and run from this directory:

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5003>. Add a normal YouTube watch, short, `youtu.be`, or
embed URL. The server validates the host and video ID, then emits only a
privacy-enhanced `youtube-nocookie.com/embed/<id>` iframe URL. Arbitrary iframe
URLs are rejected by both the Flask input validator and Teloce's SSR renderer.

The rendered iframe includes a `sandbox` attribute and the external link uses
`rel="noopener noreferrer"`. Because the SSR expression subset cannot call
browser helpers, the template keeps a documented `S1002`/`S1009` suppression
for the server-validated `embed_url`; see [Lesson 49](../../docs/lessons/49-security-hardening.md).

The app uses `pathlib.Path`, UTF-8 files, and URL paths built with `url_for`, so
it works from Windows PowerShell, Command Prompt, or a POSIX shell.
