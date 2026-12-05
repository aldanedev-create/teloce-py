/**
 * Development error overlay.
 *
 * Shows build and runtime errors on top of the page, the way React/Vite dev servers do, so a failure is
 * visible in the browser instead of only in the terminal or the console. `teloce dev` and `teloce watch`
 * serve and inject this file automatically; it is never part of a production build.
 *
 * Sources of errors:
 * - build errors pushed by the dev server through {@link ErrorOverlay.setBuildErrors};
 * - Teloce's own `teloce:error` window event (expression, event handler, lifecycle, hydration, PPR);
 * - uncaught exceptions and unhandled promise rejections.
 *
 * Safety: the overlay is built with DOM APIs and `textContent` only. Error text can contain markup from a
 * template or a server response, and none of it is ever parsed as HTML. It lives in a closed-off Shadow
 * DOM so application CSS cannot restyle or hide it.
 *
 * @module
 */

/**
 * A compile or build failure, as produced by `teloce.debug.overlay.normalize_build_errors`. There is no line
 * or column: the compiler's positions are relative to the failing block, so they cannot be shown as a file
 * position. Where the compiler knows one it is already part of `message`.
 * @typedef {{ file?: string | null, message?: unknown, code?: string | null, suggestions?: unknown,
 *   notes?: unknown }} BuildErrorInfo
 */

/**
 * The detail of a `teloce:error` event.
 * @typedef {{ category?: string, phase?: string, component?: string, filename?: string, line?: number,
 *   column?: number, expression?: string | null, message?: unknown, stack?: unknown }} RuntimeErrorInfo
 */

/**
 * @typedef {object} OverlayOptions
 * @property {boolean} [captureGlobalErrors] Also show uncaught exceptions and unhandled rejections. Default true.
 */

/**
 * @typedef {object} ErrorOverlay
 * @property {(errors: BuildErrorInfo[]) => void} setBuildErrors Replace the build errors. An empty list clears them.
 * @property {(detail: RuntimeErrorInfo) => void} report Show one runtime error.
 * @property {() => void} open Show the overlay if there is anything to show.
 * @property {() => void} dismiss Hide the overlay. A small badge remains so it can be reopened.
 * @property {() => void} clear Forget every error and hide the overlay.
 * @property {() => void} destroy Remove the overlay and every listener it added.
 * @property {number} count Number of distinct errors currently held.
 */

/**
 * @typedef {object} OverlayEntry
 * @property {string} key
 * @property {'build' | 'runtime'} kind
 * @property {string} title
 * @property {string} message
 * @property {string} location
 * @property {string | null} code
 * @property {string | null} expression
 * @property {string[]} suggestions
 * @property {string[]} notes
 * @property {string} stack
 * @property {number} count
 */

const HOST_TAG = 'teloce-error-overlay';
const MAX_RUNTIME_ENTRIES = 50;
const MAX_TEXT = 8000;
const MAX_LIST = 20;

/** @type {{ __teloceErrorOverlay?: ErrorOverlay }} */
const __state = /** @type {any} */ (globalThis);

const STYLE = `
:host { all: initial; }
* { box-sizing: border-box; }
.backdrop {
  position: fixed; inset: 0; z-index: 2147483647; overflow: auto; padding: 4vh 16px;
  background: rgba(10, 12, 18, 0.72); color: #e8eaf0;
  font: 14px/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
}
.card {
  max-width: 880px; margin: 0 auto; border-radius: 10px; overflow: hidden;
  background: #181b24; border: 1px solid #343a4d; border-top: 4px solid #ff5f6d;
  box-shadow: 0 18px 60px rgba(0, 0, 0, 0.55);
}
.card.runtime { border-top-color: #ffb454; }
header { display: flex; align-items: center; gap: 12px; padding: 14px 18px; border-bottom: 1px solid #2a3042; }
h1 { margin: 0; font-size: 15px; font-weight: 700; letter-spacing: 0.02em; color: #ff8a94; flex: 1; }
.card.runtime h1 { color: #ffc978; }
.pager { display: inline-flex; align-items: center; gap: 6px; color: #9aa3ba; font-size: 12px; }
button {
  font: inherit; color: #e8eaf0; background: #232838; border: 1px solid #3a4157; border-radius: 6px;
  padding: 3px 10px; cursor: pointer;
}
button:hover { background: #2d3348; }
button:focus-visible, summary:focus-visible { outline: 2px solid #7cb7ff; outline-offset: 2px; }
button[disabled] { opacity: 0.4; cursor: default; }
.body { padding: 18px; display: grid; gap: 14px; }
.message { margin: 0; font-size: 15px; font-weight: 600; white-space: pre-wrap; overflow-wrap: anywhere; }
.meta { margin: 0; color: #9aa3ba; font-size: 12px; overflow-wrap: anywhere; }
.meta code, .expr code { color: #cfd6ea; }
.tag { display: inline-block; padding: 0 6px; margin-right: 6px; border-radius: 4px; background: #2a3042; color: #cfd6ea; }
.expr { margin: 0; font-size: 12px; color: #9aa3ba; overflow-wrap: anywhere; }
pre {
  margin: 0; padding: 12px 14px; overflow: auto; border-radius: 8px; background: #10131b;
  border: 1px solid #2a3042; font: inherit; font-size: 12px; line-height: 1.55;
}
.fix { margin: 0; padding: 10px 14px; border-left: 3px solid #5fd49b; background: #14231d; border-radius: 4px; color: #bff0d6; }
.fix div + div { margin-top: 4px; }
.notes { margin: 0; padding-left: 18px; color: #9aa3ba; font-size: 12px; }
details summary { cursor: pointer; color: #9aa3ba; font-size: 12px; margin-bottom: 8px; }
details pre { color: #b8c0d8; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
footer { padding: 10px 18px; border-top: 1px solid #2a3042; color: #6f7893; font-size: 11px; }
.pill {
  position: fixed; left: 14px; bottom: 14px; z-index: 2147483647; border-radius: 999px; padding: 6px 14px;
  background: #3a1a20; border-color: #ff5f6d; color: #ffb3bb; font: 600 12px/1.4 ui-monospace, Menlo, Consolas, monospace;
}
.pill.runtime { background: #3a2c14; border-color: #ffb454; color: #ffd9a0; }
`;

/**
 * Create an element and append children. Strings become text nodes; nothing is parsed as HTML.
 * @param {string} tag
 * @param {Record<string, string> | null} attrs
 * @param {...(Node | string | null | undefined | false)} children
 * @returns {HTMLElement}
 */
function h(tag, attrs, ...children) {
  const element = document.createElement(tag);
  if (attrs) for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    element.append(typeof child === 'string' ? document.createTextNode(child) : child);
  }
  return element;
}

/** @param {unknown} value @returns {string} */
function text(value) {
  const result = typeof value === 'string' ? value : value === null || value === undefined ? '' : String(value);
  return result.length > MAX_TEXT ? result.slice(0, MAX_TEXT) + '\n… (truncated)' : result;
}

/** @param {unknown} value @returns {number | null} */
function positiveInt(value) {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? Math.floor(value) : null;
}

/** @param {unknown} value @returns {string[]} */
function textList(value) {
  return Array.isArray(value) ? value.slice(0, MAX_LIST).map(text).filter(Boolean) : [];
}

/** @param {BuildErrorInfo} info @returns {OverlayEntry} */
function buildEntry(info) {
  const message = text(info.message) || 'Build failed';
  const location = typeof info.file === 'string' ? info.file : '';
  return {
    key: `build|${location}|${info.code || ''}|${message}`, kind: 'build', title: 'Build error', message, location,
    code: typeof info.code === 'string' && info.code ? info.code : null, expression: null,
    suggestions: textList(info.suggestions), notes: textList(info.notes), stack: '', count: 1,
  };
}

const RUNTIME_TITLES = /** @type {Record<string, string>} */ ({
  hydration: 'Hydration error', ppr: 'Streaming (PPR) error', runtime: 'Runtime error',
});

/** @param {RuntimeErrorInfo} detail @returns {OverlayEntry} */
function runtimeEntry(detail) {
  const message = text(detail.message) || 'Unknown error';
  const component = text(detail.component);
  const phase = text(detail.phase);
  const line = positiveInt(detail.line);
  const column = positiveInt(detail.column);
  const where = [component, phase].filter(Boolean).join(' · ');
  // The compiler finds an expression by searching the component source, and the runtime's filename is the
  // compiled module, not the .vel file. So a line is a hint ("near"), never a file position.
  const at = line ? `${line}${column ? `:${column}` : ''}` : '';
  // An uncaught error carries the browser's own position in a script it loaded, which is exact.
  const near = !at ? '' : phase === 'uncaught' && typeof detail.filename === 'string' && detail.filename
    ? `${detail.filename}:${at}` : `near line ${line}${column ? `, column ${column}` : ''} of the component source`;
  const category = typeof detail.category === 'string' ? detail.category : 'runtime';
  return {
    key: `runtime|${category}|${component}|${phase}|${message}`, kind: 'runtime',
    title: RUNTIME_TITLES[category] || RUNTIME_TITLES.runtime, message,
    location: [where, near].filter(Boolean).join(' — '), code: null,
    expression: typeof detail.expression === 'string' && detail.expression ? text(detail.expression) : null,
    suggestions: [], notes: [], stack: text(detail.stack), count: 1,
  };
}

/**
 * Install the overlay. Calling it again returns the existing instance, so a page can load it from more than
 * one place without every error being shown twice. Outside a browser it returns an inert controller.
 *
 * @param {OverlayOptions} [options]
 * @returns {ErrorOverlay}
 */
export function installErrorOverlay(options = {}) {
  if (__state.__teloceErrorOverlay) return __state.__teloceErrorOverlay;
  if (typeof document === 'undefined' || typeof window === 'undefined' || !document.documentElement) {
    return { setBuildErrors() {}, report() {}, open() {}, dismiss() {}, clear() {}, destroy() {}, count: 0 };
  }

  const captureGlobalErrors = options.captureGlobalErrors !== false;
  /** @type {OverlayEntry[]} */
  let buildEntries = [];
  /** @type {OverlayEntry[]} */
  let runtimeEntries = [];
  let index = 0;
  let visible = false;
  /** @type {Element | null} */
  let returnFocus = null;

  const host = document.createElement(HOST_TAG);
  host.hidden = true;
  const shadow = host.attachShadow({ mode: 'open' });
  document.documentElement.append(host);

  const all = () => [...buildEntries, ...runtimeEntries];

  /** @param {OverlayEntry} entry @returns {HTMLElement[]} */
  function renderBody(entry) {
    /** @type {HTMLElement[]} */
    const parts = [h('p', { class: 'message' }, entry.message)];
    const meta = [entry.code ? h('span', { class: 'tag' }, entry.code) : null, entry.location ? h('code', null, entry.location) : null];
    if (meta.some(Boolean)) parts.push(h('p', { class: 'meta' }, ...meta));
    if (entry.expression) parts.push(h('p', { class: 'expr' }, 'Expression: ', h('code', null, entry.expression)));
    if (entry.suggestions.length) {
      parts.push(h('div', { class: 'fix' }, ...entry.suggestions.map(item => h('div', null, `Fix: ${item}`))));
    }
    if (entry.notes.length) parts.push(h('ul', { class: 'notes' }, ...entry.notes.map(item => h('li', null, item))));
    if (entry.stack) parts.push(h('details', null, h('summary', null, 'Stack trace'), h('pre', null, entry.stack)));
    return parts;
  }

  function render() {
    const entries = all();
    const focusedAction = /** @type {HTMLElement | null} */ (shadow.activeElement)?.getAttribute('data-action') || null;
    shadow.replaceChildren(h('style', null, STYLE));
    if (!entries.length) return;
    index = Math.min(index, entries.length - 1);
    const entry = entries[index];
    const kindClass = entry.kind === 'runtime' ? 'runtime' : 'build';

    if (!visible) {
      const label = entries.length === 1 ? '1 error' : `${entries.length} errors`;
      const pill = h('button', { class: `pill ${kindClass}`, 'data-action': 'open', type: 'button', 'aria-label': `Show ${label}` }, `⚠ ${label}`);
      pill.addEventListener('click', open);
      shadow.append(pill);
      return;
    }

    const prev = h('button', { 'data-action': 'prev', type: 'button', 'aria-label': 'Previous error' }, '‹');
    const next = h('button', { 'data-action': 'next', type: 'button', 'aria-label': 'Next error' }, '›');
    if (index === 0) prev.setAttribute('disabled', '');
    if (index === entries.length - 1) next.setAttribute('disabled', '');
    prev.addEventListener('click', () => go(-1));
    next.addEventListener('click', () => go(1));
    const close = h('button', { 'data-action': 'close', type: 'button', 'aria-label': 'Dismiss (Esc)' }, '✕');
    close.addEventListener('click', dismiss);

    const title = entry.count > 1 ? `${entry.title} (×${entry.count})` : entry.title;
    const card = h('section', { class: `card ${kindClass}`, role: 'alertdialog', 'aria-modal': 'true', 'aria-labelledby': 'teloce-overlay-title' },
      h('header', null,
        h('h1', { id: 'teloce-overlay-title' }, title),
        entries.length > 1 && h('span', { class: 'pager' }, prev, `${index + 1} of ${entries.length}`, next),
        close),
      h('div', { class: 'body' }, ...renderBody(entry)),
      h('footer', null, 'Development only · Esc to dismiss' + (entries.length > 1 ? ' · ← → to browse' : '')));
    const backdrop = h('div', { class: 'backdrop' }, card);
    backdrop.addEventListener('mousedown', event => { if (event.target === backdrop) dismiss(); });
    shadow.append(backdrop);

    const target = focusedAction && /** @type {HTMLElement | null} */ (shadow.querySelector(`[data-action="${focusedAction}"]:not([disabled])`))
      || /** @type {HTMLElement} */ (shadow.querySelector('[data-action="close"]'));
    target.focus();
  }

  /** @param {number} step */
  function go(step) {
    index = Math.max(0, Math.min(all().length - 1, index + step));
    render();
  }

  /** @param {KeyboardEvent} event */
  function onKeydown(event) {
    if (!visible) return;
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); dismiss(); return; }
    if (event.key === 'ArrowLeft') { go(-1); return; }
    if (event.key === 'ArrowRight') { go(1); return; }
    if (event.key === 'Tab') {
      const items = /** @type {HTMLElement[]} */ ([...shadow.querySelectorAll('button:not([disabled]), summary')]);
      if (!items.length) return;
      const active = shadow.activeElement;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && (active === first || !active)) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && (active === last || !active)) { event.preventDefault(); first.focus(); }
    }
  }

  function open() {
    if (!all().length) return;
    if (!visible) {
      returnFocus = document.activeElement;
      visible = true;
      window.addEventListener('keydown', onKeydown, true);
    }
    host.hidden = false;
    render();
  }

  function dismiss() {
    if (visible) {
      visible = false;
      window.removeEventListener('keydown', onKeydown, true);
      const previous = returnFocus;
      returnFocus = null;
      render();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    }
    host.hidden = all().length === 0;
  }

  function clear() {
    buildEntries = [];
    runtimeEntries = [];
    index = 0;
    visible = false;
    window.removeEventListener('keydown', onKeydown, true);
    render();
    host.hidden = true;
  }

  /** @param {BuildErrorInfo[]} errors */
  function setBuildErrors(errors) {
    const next = (Array.isArray(errors) ? errors : []).slice(0, MAX_LIST).map(item => buildEntry(item && typeof item === 'object' ? item : { message: item }));
    const changed = next.length !== buildEntries.length || next.some((entry, position) => entry.key !== buildEntries[position].key);
    buildEntries = next;
    if (!next.length) {
      if (!all().length) { clear(); return; }
      host.hidden = false;
      render();
      return;
    }
    if (changed) index = 0;
    open();
  }

  /** @param {RuntimeErrorInfo} detail */
  function report(detail) {
    try {
      const entry = runtimeEntry(detail && typeof detail === 'object' ? detail : { message: detail });
      const existing = runtimeEntries.find(item => item.key === entry.key);
      if (existing) {
        existing.count += 1;
        if (visible) render();
        return;
      }
      if (runtimeEntries.length >= MAX_RUNTIME_ENTRIES) return;
      runtimeEntries.push(entry);
      index = buildEntries.length + runtimeEntries.length - 1;
      open();
    } catch (_) { /* The overlay must never throw into the page it is reporting on. */ }
  }

  /** @param {Event} event */
  const onTeloceError = event => report(/** @type {CustomEvent<RuntimeErrorInfo>} */ (event).detail);
  /** @param {ErrorEvent} event */
  const onWindowError = event => report({
    category: 'runtime', phase: 'uncaught', message: event.message || String(event.error),
    stack: event.error && event.error.stack, filename: event.filename || undefined,
    line: event.lineno || undefined, column: event.colno || undefined,
  });
  /** @param {PromiseRejectionEvent} event */
  const onRejection = event => {
    const reason = event.reason;
    report({ category: 'runtime', phase: 'unhandledrejection', message: reason && reason.message !== undefined ? reason.message : reason, stack: reason && reason.stack });
  };

  window.addEventListener('teloce:error', onTeloceError);
  if (captureGlobalErrors) {
    window.addEventListener('error', onWindowError);
    window.addEventListener('unhandledrejection', onRejection);
  }

  /** @type {ErrorOverlay} */
  const controller = {
    setBuildErrors, report, open, dismiss, clear,
    destroy() {
      window.removeEventListener('teloce:error', onTeloceError);
      window.removeEventListener('error', onWindowError);
      window.removeEventListener('unhandledrejection', onRejection);
      window.removeEventListener('keydown', onKeydown, true);
      host.remove();
      if (__state.__teloceErrorOverlay === controller) delete __state.__teloceErrorOverlay;
    },
    get count() { return all().length; },
  };
  __state.__teloceErrorOverlay = controller;
  return controller;
}
