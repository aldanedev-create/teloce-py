# Teloce UI sign-in

This Flask example uses the packaged `teloce/ui` components for a CSRF-protected
sign-in form. The demo account is `demo@example.com` with password
`teloce-demo`; replace the in-memory check with your application's
authentication service.

```bash
python -m pip install -r requirements.txt
python build.py
python app.py
```

Open <http://127.0.0.1:5003>. The build compiles only the UI components imported
by the page and their component dependencies.
