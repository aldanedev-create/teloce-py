<p class="home-eyebrow">A Python-native compiler and browser runtime</p>

# Build browser interfaces with Python in your stack.

<p class="home-lead">Write a single-file component, compile it to browser assets, and keep the Python framework you already use. Teloce works with Flask, Django, FastAPI, and other Python hosts.</p>

<div class="install-panel">
  <span>Install Teloce-Py</span>
  <pre><code class="language-bash">python -m pip install teloce-py</code></pre>
  <a class="btn btn-primary home-cta" href="#/docs/getting-started">Get started <i class="bi bi-arrow-right" aria-hidden="true"></i></a>
</div>

<section class="home-section" id="products">
  <p class="section-kicker">The toolkit</p>
  <h2>One component layer. Your Python application stays yours.</h2>
  <p>Teloce owns the `.vel` compiler and browser interface. Your server keeps routing, data, authentication, and authorization.</p>
  <div class="home-product-grid">
    <article class="product-card">
      <span class="product-icon"><i class="bi bi-braces" aria-hidden="true"></i></span>
      <h3>The `.vel` compiler</h3>
      <p>Compile templates, scripts, and scoped styles into browser modules. Use Teloce directives, aliases, imported components, and actionable diagnostics.</p>
      <a href="getting-started.md">Start with a component <i class="bi bi-arrow-right" aria-hidden="true"></i></a>
    </article>
    <article class="product-card">
      <span class="product-icon"><i class="bi bi-lightning-charge" aria-hidden="true"></i></span>
      <h3>Reactive runtime</h3>
      <p>Signals, computed state, component props and events, keyed updates, router state, lifecycle cleanup, SSR, and hydration run in the browser.</p>
      <a href="features.md">Explore runtime features <i class="bi bi-arrow-right" aria-hidden="true"></i></a>
    </article>
    <article class="product-card">
      <span class="product-icon"><i class="bi bi-ui-checks" aria-hidden="true"></i></span>
      <h3><code>teloce/ui</code></h3>
      <p>Accessible buttons, forms, inputs, cards, alerts, modals, tables, and navigation, with responsive styles and light/dark theme tokens.</p>
      <a href="ui.md">Browse UI components <i class="bi bi-arrow-right" aria-hidden="true"></i></a>
    </article>
    <article class="product-card">
      <span class="product-icon"><i class="bi bi-cloud-arrow-up" aria-hidden="true"></i></span>
      <h3>Python framework integration</h3>
      <p>Serve compiled assets from Flask, Django, FastAPI, or a Jinax-based application. Teloce does not replace your server or database.</p>
      <a href="frameworks.md">Connect a Python backend <i class="bi bi-arrow-right" aria-hidden="true"></i></a>
    </article>
    <article class="product-card">
      <span class="product-icon"><i class="bi bi-terminal" aria-hidden="true"></i></span>
      <h3>CLI and build workflow</h3>
      <p>Create a project, build production assets, watch files, lint components, and use source maps or asset hashing from Python tooling.</p>
      <a href="cli.md">Read the CLI guide <i class="bi bi-arrow-right" aria-hidden="true"></i></a>
    </article>
    <article class="product-card">
      <span class="product-icon"><i class="bi bi-shield-check" aria-hidden="true"></i></span>
      <h3>Plugins and security tools</h3>
      <p>Extend the runtime with filters and plugins, and use compiler diagnostics plus browser and Python helpers for safer interfaces.</p>
      <a href="plugins.md">Explore plugins</a>
      <span class="card-separator">·</span>
      <a href="security.md">Security guide</a>
    </article>
  </div>
</section>

<section class="home-section" id="in-practice">
  <p class="section-kicker">From source to interface</p>
  <h2>Describe the UI in `.vel`</h2>
  <p>A component keeps its template, state, and styles together. The preview below is a static rendering of the documented component; it is not a live compiled demo.</p>
  <div class="code-preview-grid">
    <div class="code-panel">
      <p class="panel-label">static/js/App.vel</p>
      <pre><code class="language-html">&lt;template&gt;
  &lt;main class="app"&gt;
    &lt;h1&gt;{{ title }}&lt;/h1&gt;
    &lt;button @click="increment"&gt;
      Clicked {{ count }} times
    &lt;/button&gt;
  &lt;/main&gt;
&lt;/template&gt;

&lt;script&gt;
export default {
  data() { return { title: "My Python app", count: 0 }; },
  methods: { increment() { this.count++; } }
};
&lt;/script&gt;</code></pre>
    </div>
    <div class="result-panel">
      <p class="panel-label">Rendered result · preview</p>
      <div class="preview-browser">
        <div class="preview-window-bar"><span></span><span></span><span></span><small>your-app</small></div>
        <div class="preview-app">
          <h3>My Python app</h3>
          <button type="button" class="preview-button">Clicked 0 times</button>
        </div>
      </div>
      <p class="preview-caption">The compiler connects template expressions to reactive component state.</p>
    </div>
  </div>
</section>

<section class="home-section" id="ready-made-ui">
  <p class="section-kicker">Ready-made components</p>
  <h2>Build common interfaces without starting from zero</h2>
  <p>Import only the UI components a page uses. The build emits those components and their dependencies.</p>
  <div class="code-preview-grid">
    <div class="code-panel">
      <p class="panel-label">A sign-in form</p>
      <pre><code class="language-html">&lt;UiCard title="Sign in"&gt;
  &lt;UiForm action="/login"&gt;
    &lt;UiInput name="email" label="Email" type="email" /&gt;
    &lt;UiButton type="submit"&gt;Sign in&lt;/UiButton&gt;
  &lt;/UiForm&gt;
&lt;/UiCard&gt;</code></pre>
      <a class="code-panel-link" href="ui.md">Read about <code>teloce/ui</code> <i class="bi bi-arrow-right" aria-hidden="true"></i></a>
    </div>
    <div class="result-panel">
      <p class="panel-label">Rendered result · preview</p>
      <div class="preview-card">
        <h3>Sign in</h3>
        <label>Email <input type="email" value="name@example.com" readonly></label>
        <button type="button" class="preview-button">Sign in</button>
      </div>
      <p class="preview-caption">Native controls, visible focus styles, and server error handling are part of the components.</p>
    </div>
  </div>
</section>

<section class="home-section" id="examples">
  <p class="section-kicker">Built with Teloce</p>
  <h2>Runnable examples, not customer claims</h2>
  <p>These repository examples show real integrations. They are teaching projects, not customer endorsements or production security guarantees.</p>
  <div class="example-links">
    <a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples/ui-login">Flask sign-in with <code>teloce/ui</code><i class="bi bi-arrow-up-right" aria-hidden="true"></i></a>
    <a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples/ui-users">Flask users CRUD and search<i class="bi bi-arrow-up-right" aria-hidden="true"></i></a>
    <a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples/fastapi-cms">FastAPI CMS<i class="bi bi-arrow-up-right" aria-hidden="true"></i></a>
    <a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples/flaxon-network">Flaxon network dashboard<i class="bi bi-arrow-up-right" aria-hidden="true"></i></a>
  </div>
  <p><a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples">View all example projects</a></p>
</section>

<section class="home-community" id="community">
  <div>
    <p class="section-kicker">Community</p>
    <h2>Build with us</h2>
    <p>Report a reproducible bug, suggest a feature, or contribute code and documentation. No events or testimonials are listed until there is verified information to share.</p>
  </div>
  <div class="community-actions">
    <a class="btn btn-primary" href="https://github.com/aldanedev-create/teloce-py/issues">Open an issue</a>
    <a class="btn btn-outline-secondary" href="https://github.com/aldanedev-create/teloce-py/blob/main/CONTRIBUTING.md">Contributing guide</a>
  </div>
</section>

<footer class="site-footer">
  <div class="footer-brand"><span class="brand-mark" aria-hidden="true">T</span><span>Teloce-Py</span></div>
  <div class="footer-links">
    <div><strong>Learn</strong><a href="getting-started.md">Getting started</a><a href="ui.md">UI components</a><a href="features.md">Feature list</a></div>
    <div><strong>Explore</strong><a href="#/blog">Release notes</a><a href="#/examples">Examples</a><a href="#/community">Community</a><a href="#/build-with-ai">Build with AI</a></div>
    <div><strong>Project</strong><a href="https://github.com/aldanedev-create/teloce-py">GitHub repository</a><a href="https://github.com/aldanedev-create/teloce-py/tree/main/examples">Examples</a><a href="https://github.com/aldanedev-create/teloce-py/blob/main/LICENSE">MIT license</a></div>
  </div>
</footer>
