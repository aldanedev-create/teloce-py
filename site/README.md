# Teloce documentation site

The tracked files in this directory are the site shell, Markdown sources, and
assets. Published docs, navigation, search data, UI demos, and AI indexes are
generated and ignored by Git so `docs/` and the example READMEs stay their
sources of truth.

Build the static output from the repository root:

```bash
python -m pip install -e .
python scripts/sync_docs.py
python scripts/sync_site_content.py
python scripts/build_site_demos.py
python scripts/check_site.py
```

Preview it at the root with `python -m http.server --directory site`. The
assets and routes also work under the `/teloce-py/` project-site path. Markdown
rendering, search, and syntax highlighting use the pinned CDN assets in
`index.html`, so the preview needs network access.

The `Build documentation site` workflow validates and deploys the output to
GitHub Pages on pushes to `main`. In repository settings, set **Settings →
Pages → Build and deployment → Source** to **GitHub Actions**. The connected
GitHub token did not have permission to change this repository setting
automatically.
