# Teloce-Py documentation

Teloce is the browser component layer; your Python framework remains the application layer.

## Fastest path

Read [Getting started](getting-started.md), create `static/js/App.vel`, add the small `app.py` host shown there, and run:

```bash
python app.py
```

Then open the URL printed by the server. You do not need to manually run a separate JavaScript command for this workflow.

- [Getting started](getting-started.md)
- [`.vel` syntax](vel-syntax.md)
- [Framework integration](frameworks.md)
- [Components and imports](components.md)
- [Plugins and filters](plugins.md)
- [Scoped CSS and CSS modules](scoped-css.md)
- [Router](router.md)
- [SSR and hydration](ssr-and-hydration.md)
- [Standalone runtime](standalone-runtime.md)
- [Production](production.md)
- [npm migration](npm-migration.md)
- [VS Code](vscode.md)
- [Real-world examples](real-world-examples.md)
- [Testing and stress testing](testing.md)
- [Project structure](structure.md)
- [Teloce Studio prototype](studio.md)
- [Jinax and `.vel`](jinax-and-vel.md)
- [Multiple HTML pages](multiple-html-pages.md)
- [Team workflow](team-workflow.md)
- [Compiler configuration](compiler-config.md)
- [Compiler and runtime performance](compiler-performance.md)
- [Direct DOM updates](direct-dom.md) — dependency-aware updates and safe fallback behavior
- [Runtime API reference](runtime-reference.md)
- [Security guide](security.md)
- [Vercel deployment](deployment-vercel.md)
- [npm compatibility](compatibility.md)
- [Release status](status.md)
- [Animation and Three.js lesson](lessons/13-animation-and-threejs.md)
- [Demo UI framework lesson](lessons/14-demo-framework.md)
- [Plugin authoring lesson](lessons/15-plugin-authoring.md)
- [How Teloce-Py works under the hood](lessons/16-how-teloce-works.md)
- [CLI workflow](lessons/17-cli-workflow.md)
- [Teloce Motion Lab showcase](lessons/18-teloce-showcase.md) — [open the live website](https://teloce-showcase.vercel.app/)
- [Signals and reactivity](lessons/19-signals-and-reactivity.md)
- [Flaxon runtime notebook](lessons/20-flaxon-runtime-notebook.md)
- [Runtime files and router guide](lessons/21-runtime-files-and-router.md)
- [Build a working Vel IDE with `.vel` and Flask](lessons/22-build-a-vel-ide.md) — [source repository](https://github.com/aldanedev-create/vel-ide)
- [PySeek live search-engine showcase](lessons/12-search-engine-showcase.md)
- [Production architecture, SSR, security, and release verification](lessons/23-production-architecture.md)
- [Optimized project structure](lessons/file-structure.md)
- [Fast Dev-Facts](lessons/fast-dev-facts.md)
- [Build a real CRUD API application](lessons/26-crud-api.md)
- [Production debugging workflow](lessons/27-production-debugging.md)
- [Make a single-page app with automatic routing](lessons/37-making-a-spa.md)
- [Data-story feature showcase](../examples/data-story/README.md)
- [Automatic components and `$attrs`](lessons/38-components-and-attrs.md)
- [Virtual lists](lessons/39-virtual-lists.md)
- [Sortable data tables](lessons/40-data-tables.md)
- [CSV and Python data shaping](lessons/41-data-loading.md)
- [Memoized rendering](lessons/42-memo-performance.md)
- [Scrollytelling](lessons/43-scrollytelling.md)
- [Shareable state and exports](lessons/44-sharing-and-exports.md)
- [Polling and live data](lessons/45-live-data.md)
- [DOM actions](lessons/46-use-actions.md)
- [Static components and embed builds](lessons/47-static-and-embed.md)
- [Flask YouTube library with SSR](lessons/48-flask-youtube-ssr.md)
- [Security hardening from build to browser](lessons/49-security-hardening.md) — [security example](../examples/security/README.md)
- [Packaged UI components and component `v-model`](lessons/50-ui-components-and-component-model.md)
- [A searchable Flask users manager](lessons/51-ui-users-crud.md) — [runnable example](../examples/ui-users/)
- [Flask YouTube SSR example](../examples/flask-youtube-ssr/README.md)

## Security guides

- [Security guide](security.md)
- [Secure browser API](security/secure-api.md)
- [Sanitization](security/sanitization.md)
- [URL security](security/url-security.md)
- [CSRF protection](security/csrf.md)
- [Content Security Policy](security/content-security-policy.md)
- [Subresource Integrity](security/subresource-integrity.md)
- [Secret scanning](security/secret-scanning.md)
- [Security diagnostics](security/security-diagnostics.md)
- [Framework integration](security/framework-integration.md)
- [Threat model](security/threat-model.md)
- [Security audit](audits/security-audit.md) · [Architecture audit](audits/architecture-audit.md) · [Bug audit](audits/bug-audit.md)

## Reference pages

- [Cheatsheet](cheatsheet.md) — application patterns and syntax at a glance
- [CLI](cli.md) — all supported commands and options
- [Architecture](architecture.md) — compiler and browser boundaries
- [API](api.md) — Python compiler APIs
- [Errors](errors.md) — diagnostics and debugging
- [Support](support.md) — issue-reporting information
- [Debugging](debugging.md) — compiler, browser, API, and deployment workflow
- [Troubleshooting](troubleshooting.md) — fixes for common `.vel`, PWA, Python, and Vercel issues
## Lessons

Start with the guided [Teloce-Py and Flaxon lessons](lessons/README.md). They cover `.vel` syntax, reusable components, Python framework integration, production habits, and building an original OS-style web application.

- [MinifyJS production integration](minifyjs.md)

- [Publishing releases](publishing.md)
