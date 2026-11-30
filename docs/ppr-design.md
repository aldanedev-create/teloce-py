# Partial Prerendering (PPR) design

Status: implemented on the main branch. This file records the design decisions and implementation
constraints for the current PPR renderer, compiler, client boundary runtime, and host adapters.
The implementation is covered by compiler, streaming, ASGI, and browser integration tests.

## Goal

Let a Teloce Python host flush a complete HTML shell immediately and stream expensive, independent
regions of the same page afterwards, without running component JavaScript on the server and without
weakening any existing SSR limit.

The shell must be usable and hydratable on its own. Each streamed region is an explicitly marked
boundary with its own loader, its own public props, its own timeout and its own fallback.

## What already exists (main at `3727ce2`)

| Piece | Behavior today |
| --- | --- |
| `server/compiler.py` | Turns the template AST into a validated JSON program, `version: 1`, node ops `text`, `expression`, `if`, `for`, `slot`, `dynamic_component`, `component`, `element`. |
| `server/renderer.py` | Synchronous interpreter of that program. LRU+TTL cache keyed on `(entry, props_json, request payload)`. `clear_cache(entry)`. |
| `Renderer.render_stream()` | Awaits the whole render, then slices finished HTML into chunks. Not progressive. Kept unchanged for compatibility. |
| `cli/prerender.py` | Builds the full document (head, CSS links, `#app`, hydrate script) inline; not reusable by hosts. |
| `runtime/compiled.js` | Hydrates a root marked `data-teloce-ssr="1"` and mounts child components marked `data-teloce-ssr-boundary`. |

## Decisions

### 1. No component JavaScript on the server

Unchanged from the current SSR contract. The only server code is the host's Python loaders and the
existing safe expression subset. A loader returns plain JSON; it is validated by `public_data` exactly
like `server_data` is today. No `data()`, no `computed`, no hooks, no Node.

### 2. Boundaries are explicit and data comes from named loaders

```html
<Defer id="activity">
  <ul><li v-for="row in rows">{{ row.label }}</li></ul>
  <template #fallback><p>Loading activity…</p></template>
  <template #error><p>Activity is unavailable.</p></template>
</Defer>
```

```python
async for chunk in renderer.stream(
    "ui/App.html",
    shell_data,
    defer={"activity": load_activity},
    request=request,
    timeouts={"activity": 2.0},
):
    ...
```

Ids are author-written and must be unique in a program. A loader's result is visible only inside its
own boundary: it is merged into that boundary's scope, never into the global props.

`<Defer>` is parsed by the existing template parser as an ordinary component tag, so the feature needs
no parser change: the compiler recognizes the tag by name (case-insensitive, like `slot`) and reads the
`id` attribute. `#fallback` and `#error` arrive as child `<template>` elements with an attribute of that
name, which is exactly what the parser already produces.

### 3. Boundaries are top-level only (version 1)

`<Defer>` is rejected inside `v-for`, inside `v-if`, and inside another `<Defer>`. A boundary's identity
must be stable in the shell, so a row-scoped or nested boundary has no id the client can address. This
is a compile diagnostic (`SSR_DEFER_SCOPE`), not a runtime fallback.

A shell marked cacheable (`render(..., cacheable=True)`) rejects any expression that reads `request`.
Those values change per user; caching that shell would leak them to the next visitor.

### 4. Boundary protocol (wire format)

The shell contains, per boundary, an inert element:

```html
<div data-teloce-defer="activity" data-teloce-defer-state="pending"
     data-teloce-defer-props='{...}' hidden>
  <template data-teloce-defer-fallback><p>Loading activity…</p></template>
</div>
```

A boundary whose loader has not answered yet is `hidden` so a crawler or a reader without JavaScript
sees nothing rather than a permanent "Loading" line. When the host flushes the shell there is one
exception: if a loader already resolved before the shell flushed, the boundary is emitted `settled`
with its content and the pending marker never appears.

A late boundary is one inert template, then one module that mounts it:

```html
<template data-teloce-flush="activity">
  <ul>…escaped server HTML…</ul>
</template>
<script type="module" nonce="…">import ...registerBoundary('activity', ...)</script>
```

`<template>` content is inert when parsed and when cloned into the document: no `<script>`, no event
handler attribute and no `<img onerror>` inside it can run. That is what lets the renderer stream data
without ever having to write executable script derived from data. The only script is a fixed module the
host points at (`boundaries.js` plus the entry's client module), carrying the host's CSP nonce when the
host set one.

Failure uses the same envelope with `data-teloce-defer-error` on the template, so the error fallback is
escaped server HTML like any other content.

### 5. Program version

Programs that contain at least one `<Defer>` are emitted as `version: 2`; programs without one stay
`version: 1` and render byte-identically. The renderer accepts both. A 1 program renders through the
existing code path with an empty `RenderResult.deferred`; a 2 program is rejected by an older renderer
with the existing "Unsupported SSR artifact version" message instead of silently dropping boundaries.
Manifest stays `version: 1` because entries are still resolved the same way.

### 6. Client behavior (proved in M0)

`runtime/boundaries.js` owns the swap. It is data-driven:

* `startBoundaries()` shows each pending boundary's fallback and applies any payload that arrived early.
* `registerBoundary(id, hydrate)` records how to mount one boundary and sweeps payloads that are already
  waiting. A payload that lands before the component module loads is applied at registration time.
* Settled and hydrated are separate facts. A payload can be settled before a hydrator exists; the
  hydrator is what makes `data-teloce-defer-hydrated="1"` true.
* Hydration happens once per id for the lifetime of the document, so a duplicate chunk or a second
  `startBoundaries()` cannot hydrate the same subtree twice.
* `__teloceAdoptBoundaries(root)` lets the root hydration see final boundary markup before it compares
  shapes, so a boundary that arrives before the shell hydrates does not trigger a structural-mismatch
  reconciliation of the whole component.

The M0 spike (`tests/integration/test_ppr_spike_browser.py`) proved all four cases in Chromium against
the real module: fallback visible first, late swap plus one hydration, early payload adopted once, and
the whole flow under `script-src 'self' 'sha256-…'` with `require-trusted-types-for 'script'`.

### 7. Headers and status are frozen at the shell

Once the first byte of the shell is flushed the status code and headers are on the wire. A boundary that
times out or fails cannot change them: it becomes an in-band `#error` fragment (or is dropped, when the
author gave no `#error`). Any header that depends on boundary data (for example a per-user
`Cache-Control`) must be decided before the shell flushes. This is documented in the guide and in the
adapter docstrings.

## Assumptions

1. **Ids are unique per program.** A duplicate `id` is a compile diagnostic rather than a runtime
   ambiguity; two boundaries with one id would fight over one DOM element.
2. **A boundary's props are its own loader result.** The boundary scope also contains the shell's public
   data, so a boundary template can read a shell value; it cannot see another boundary's result.
3. **Shell caching is opt-in.** `cacheable=True` is an author assertion that the shell contains no
   per-user data; the renderer enforces the `request` part of that assertion and documents the rest.
4. **Boundary order is not guaranteed.** Chunks carry ids, so the client never assumes order. The
   renderer flushes boundaries in completion order, not author order.
5. **The host owns the response.** `Renderer.stream()` yields bytes; framing (chunked transfer,
   compression, `X-Accel-Buffering: no`) belongs to the adapter.
6. **`render_stream()` keeps its current meaning.** It is not repurposed, because hosts already rely on
   "complete before first byte" ordering for their output limits.

## Implementation notes (M1–M9)

- **Props survive DOM replacement.** The first browser build exposed a subtle
  race: the JSON props block lives inside the boundary, and both the fallback
  reveal and the payload swap call `replaceChildren`. `boundaries.js` now
  copies props into a module-level `Map` keyed by boundary id before any
  replacement, so a payload that lands before the hydrator module loads still
  reaches it.
- **Root hydration replaces boundary nodes.** The compiled client template
  now renders `<Defer>` as `<div data-teloce-defer="id" data-teloce-ssr-boundary>`
  with the same id as the server envelope. Without the marker and id, root
  hydration would turn the region into an opaque, empty node and the late
  registration could no longer find it.
- **Completion order via a queue.** Loader tasks publish `(id, data, error)`
  into an `asyncio.Queue`. Iterating a `set` of completed tasks gave arbitrary
  order when two loaders finished in one tick; the queue preserves the order
  in which they actually completed.
- **Validation is a hard error.** A loader returning non-JSON data aborts the
  stream instead of silently becoming an `#error` fragment; only an exception
  raised by the loader itself is converted to the authored fallback.
- **Cancellation needs the first yield inside `try/finally`.** Loader tasks
  are created before the shell is yielded, so closing the generator after the
  first chunk cancels them. If task creation happened after the yield, the
  cleanup block would never run and a slow loader would leak.
- **Static shells have no shell expressions.** The build renders a shell with
  an empty context, so a cacheable static shell must keep all variable content
  inside `<Defer>` regions. A shell that interpolates a public value at build
  time needs a host to render it per request instead.
- **ASGI headers are lower-case bytes.** `X-Accel-Buffering: no` is set by the
  adapter, but a reverse proxy may still buffer; hosts should verify their own
  proxy configuration.
- **WSGI streaming runs on a private loop thread.** `teloce.adapters.wsgi`
  drives the same async generator from a request thread through
  `run_coroutine_threadsafe`, so Flask, Django and other WSGI hosts get one
  implementation rather than a second, subtly different renderer. A loop per
  response means a blocking loader stalls only its own request, which matters
  because WSGI loaders are usually synchronous. The cost is one daemon thread
  per in-flight streamed response, released on `close()`.
- **Loaders never run on the event loop.** A synchronous loader is called with
  `asyncio.to_thread`. Calling it inline let a `time.sleep` or a DB driver
  freeze the loop: the shell chunk was produced but its wake-up callback sat
  behind the loader, and unrelated streams waited too. This was found while
  wiring the WSGI adapter and fixed for both adapters.
- **Loaders do not see request-thread state.** They run on a worker thread or
  the loop thread, so `flask.request`, `flask.g` and thread-local sessions are
  not available inside a loader. Data comes from the shell scope, a closure or
  an explicit `request=` argument. This matches Flask's own rule for streaming
  generators, which need `stream_with_context` for the same reason.
- **A raw loop needs async-generator hooks.** `loop.run_forever()` does not
  install the hooks `asyncio.run` does, so a suspended response generator was
  only finalized by the garbage collector after the loop closed, raising
  `RuntimeError: Event loop is closed`. The WSGI driver installs the hooks and
  closes the generator before closing the loop.
