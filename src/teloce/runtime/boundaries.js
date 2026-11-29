/**
 * Progressive boundary hydration for streamed server rendering.
 *
 * A `[data-teloce-defer]` element carries its fallback markup and reaches the
 * browser with `data-teloce-defer-state="pending"`. Its payload arrives later
 * as an inert `<template data-teloce-flush="id">`, which is not executable
 * when parsed: this module moves the content into the boundary and asks the
 * component module to hydrate only that subtree with its own props.
 *
 * The protocol is data, not script. The module needs no nonce and adds no
 * inline code, so a strict `script-src 'self' 'nonce-...'` policy only has to
 * allow the host's hydration module.
 *
 * @module
 */

/** @type {Map<string, (props: Record<string, unknown>, boundary: Element) => void>} */
const __teloceBoundaryHydrators = new Map();
/** @type {Map<string, string>} */
const __teloceBoundaryProps = new Map();
/** @type {Set<string>} */
const __teloceHydrated = new Set();
/** @type {WeakSet<Element>} */
const __teloceMigrated = new WeakSet();

/** @type {Document | null} */
const __teloceDoc = typeof document === 'undefined' ? null : document;

/** @param {string} message @param {string} id @param {string} [category] */
const __teloceBoundaryReport = (message, id, category = 'ppr') => {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent('teloce:error', {
    detail: { category, component: id, message },
  }));
};

/**
 * @param {string} id
 * @returns {Element | null}
 */
export function __teloceBoundary(id) {
  if (!__teloceDoc || !id) return null;
  for (const candidate of __teloceDoc.querySelectorAll('[data-teloce-defer]')) {
    if (candidate.getAttribute('data-teloce-defer') === id) return candidate;
  }
  return null;
}

/**
 * Move JSON props from the child data block into an attribute before any
 * replaceChildren call, so they survive both the fallback and the payload
 * swap. The hydrator removes the attribute once it has consumed them.
 * @param {Element} boundary
 */
const __teloceKeepProps = (boundary) => {
  const block = boundary.querySelector(':scope > [data-teloce-defer-props]');
  if (!block) return;
  const value = block.textContent || '{}';
  const id = boundary.getAttribute('data-teloce-defer') || '';
  if (id) __teloceBoundaryProps.set(id, value);
  boundary.setAttribute('data-teloce-defer-props', value);
  block.remove();
};

/** Read and consume props from a shell block, a late block or an attribute.
 * @param {Element} boundary
 * @returns {string}
 */
const __teloceReadProps = (boundary) => {
  const id = boundary.getAttribute('data-teloce-defer') || '';
  const shell = boundary.querySelector(':scope > [data-teloce-defer-props]');
  if (shell) {
    const value = shell.textContent || '{}';
    if (id) __teloceBoundaryProps.set(id, value);
    shell.remove();
    return value;
  }
  if (id && __teloceBoundaryProps.has(id)) return __teloceBoundaryProps.get(id) ?? '{}';
  return boundary.getAttribute('data-teloce-defer-props') || '{}';
};

/**
 * Show the fallback markup the server sent for a pending boundary.
 * @param {Element} boundary
 */
export function __teloceShowFallback(boundary) {
  if (boundary.getAttribute('data-teloce-defer-state') !== 'pending') return;
  __teloceKeepProps(boundary);
  const template = /** @type {HTMLTemplateElement | null} */ (boundary.querySelector(':scope > template[data-teloce-defer-fallback]'));
  /** @type {HTMLElement} */ (boundary).hidden = false;
  if (!template) return;
  // The fallback lives in an inert template so the shell stays inert until
  // this module runs; the children cannot execute on insertion.
  boundary.replaceChildren(template.content.cloneNode(true));
}

/**
 * Mark a boundary settled and move its payload into place, once.
 * Inserting a template's inert content cannot execute anything.
 *
 * @param {Element} boundary
 * @param {Element} payload
 * @returns {boolean} Whether this call changed the boundary.
 */
export function __teloceApplyPayload(boundary, payload) {
  if (boundary.getAttribute('data-teloce-defer-state') === 'settled') return false;
  __teloceKeepProps(boundary);
  const hidden = payload.hasAttribute('data-teloce-defer-hidden');
  boundary.setAttribute(
    'data-teloce-defer-state',
    payload.hasAttribute('data-teloce-defer-error') ? 'error' : 'settled'
  );
  /** @type {HTMLElement} */ (boundary).hidden = hidden;
  if (hidden) boundary.replaceChildren();
  else boundary.replaceChildren(/** @type {HTMLTemplateElement} */ (payload).content.cloneNode(true));
  return true;
}

/**
 * Hydrate a settled boundary, once, and remember that it happened so a
 * second payload or a second start never hydrates the same subtree twice.
 *
 * @param {string} id
 * @returns {boolean} Whether a hydration ran.
 */
export function __teloceHydrateBoundary(id) {
  const boundary = __teloceBoundary(id);
  if (!boundary) return false;
  if (boundary.getAttribute('data-teloce-defer-state') === 'pending') return false;
  if (__teloceHydrated.has(id)) return false;
  const hydrate = __teloceBoundaryHydrators.get(id);
  // Settled is not hydrated: a payload can land before the component module
  // that knows how to mount the boundary has finished loading.
  if (!hydrate) return false;
  __teloceHydrated.add(id);
  // Props travel in an inert JSON data block, never in a runnable script.
  const source = __teloceReadProps(boundary);
  boundary.removeAttribute('data-teloce-defer-props');
  /** @type {Record<string, unknown>} */
  let props = {};
  try {
    props = /** @type {Record<string, unknown>} */ (JSON.parse(source));
  } catch (error) {
    __teloceBoundaryReport(`Boundary props are not JSON: ${String(error)}`, id);
    return false;
  }
  try {
    hydrate(props, boundary);
    boundary.setAttribute('data-teloce-defer-hydrated', '1');
    return true;
  } catch (error) {
    __teloceBoundaryReport(String(/** @type {Error} */ (error)?.message || error), id);
    return false;
  }
}

/**
 * Move every streamed payload into its boundary and hydrate it.
 * @param {ParentNode} [root]
 */
export function __teloceFlushBoundaries(root) {
  if (!__teloceDoc) return;
  const scope = root || __teloceDoc;
  for (const payload of [...scope.querySelectorAll('template[data-teloce-flush]')]) {
    const id = payload.getAttribute('data-teloce-flush') || '';
    const boundary = __teloceBoundary(id);
    if (!boundary) {
      __teloceBoundaryReport(`Streamed boundary "${id}" has no element`, id);
      payload.remove();
      continue;
    }
    __teloceApplyPayload(boundary, payload);
    const lateProps = __teloceDoc.querySelector(
      '[data-teloce-flush-props="' + CSS.escape(id) + '"]'
    );
    if (lateProps) {
      const value = lateProps.textContent || '{}';
      __teloceBoundaryProps.set(id, value);
      boundary.setAttribute('data-teloce-defer-props', value);
      lateProps.remove();
    }
    payload.remove();
    __teloceHydrateBoundary(id);
  }
}

/**
 * Claim a payload that arrived before the shell hydrated, without hydrating
 * it yet. The root hydration must see the final markup, otherwise it would
 * report a structural mismatch and reconcile the whole component.
 *
 * @param {Element} root
 */
export function __teloceAdoptBoundaries(root) {
  if (!root || __teloceMigrated.has(root)) return;
  __teloceMigrated.add(root);
  for (const payload of [...root.querySelectorAll('template[data-teloce-flush]')]) {
    const id = payload.getAttribute('data-teloce-flush') || '';
    const boundary = __teloceBoundary(id);
    if (!boundary) continue;
    __teloceApplyPayload(boundary, payload);
    payload.remove();
  }
}

/**
 * Register the component mount used by one boundary and sweep any payload
 * that is already waiting for it. Late registration is fine: a payload can
 * arrive before or after this call.
 *
 * @param {string} id
 * @param {(props: Record<string, unknown>, boundary: Element) => void} hydrate
 */
export function registerBoundary(id, hydrate) {
  __teloceBoundaryHydrators.set(id, hydrate);
  // Sweep, then hydrate: a payload can be waiting for this registration, and
  // other boundaries can be waiting for a registration that already exists.
  __teloceFlushBoundaries(__teloceDoc || undefined);
  __teloceHydrateBoundary(id);
}

/**
 * Start the boundary protocol. Idempotent, and safe to call before or after
 * payloads arrive. A module script never runs while the document is still
 * parsing, so this normally acts immediately; the `loading` branch covers a
 * classic script placed in the head.
 */
export function startBoundaries() {
  if (!__teloceDoc) return;
  const state = /** @type {{ __teloceBoundariesStarted?: boolean }} */ (globalThis);
  if (state.__teloceBoundariesStarted) return;
  state.__teloceBoundariesStarted = true;
  const run = () => {
    for (const boundary of __teloceDoc.querySelectorAll('[data-teloce-defer]')) {
      // Root hydration treats an opaque boundary as one node; without this
      // marker it would reconcile the streamed subtree on shape mismatch.
      boundary.setAttribute('data-teloce-ssr-boundary', '');
      __teloceShowFallback(boundary);
    }
    __teloceFlushBoundaries(__teloceDoc);
  };
  if (__teloceDoc.readyState === 'loading') {
    __teloceDoc.addEventListener('DOMContentLoaded', run, { once: true });
  } else {
    run();
  }
}
