// Shared jsdom + compiler-global harness for the runtime unit tests.
//
// The runtime source files are imported dynamically by each test file after
// installDom() has run. Node's test runner isolates test files in separate
// processes, so module-level `document` captures are deterministic per file.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { JSDOM } from 'jsdom';

const BLOCKED = new Set(['__proto__', 'prototype', 'constructor', 'caller', 'callee', 'arguments']);

/** Install a browser-like environment before importing a runtime module. */
export function installDom(body = '<div id="app"></div>') {
  const dom = new JSDOM(`<!doctype html><html><head></head><body>${body}</body></html>`, {
    url: 'https://app.test/',
    pretendToBeVisual: true,
  });
  const { window } = dom;
  const globals = [
    'window', 'document', 'DocumentFragment', 'Element', 'HTMLElement',
    'HTMLInputElement', 'HTMLSelectElement', 'HTMLTextAreaElement', 'HTMLCanvasElement',
    'HTMLDialogElement', 'HTMLAnchorElement', 'XMLSerializer', 'Node', 'Text', 'Event', 'CustomEvent',
    'MutationObserver', 'KeyboardEvent', 'MouseEvent', 'FocusEvent', 'CompositionEvent',
    'getComputedStyle',
  ];
  for (const name of globals) {
    if (name in window) {
      Object.defineProperty(globalThis, name, { value: window[name], configurable: true, writable: true });
    }
  }
  Object.defineProperty(globalThis, 'navigator', { value: window.navigator, configurable: true, writable: true });
  globalThis.CSS = {
    escape(value) {
      return String(value).replace(/[^a-zA-Z0-9_-]/g, character => `\\${character}`);
    },
  };
  globalThis.requestAnimationFrame = callback => setTimeout(() => callback(Date.now()), 0);
  globalThis.cancelAnimationFrame = handle => clearTimeout(handle);
  globalThis.IntersectionObserver = class IntersectionObserver {
    constructor(callback) { this.callback = callback; this.targets = []; }
    observe(target) { this.targets.push(target); this.callback([{ target, isIntersecting: true, intersectionRatio: 1 }], this); }
    unobserve(target) { this.targets = this.targets.filter(item => item !== target); }
    disconnect() { this.targets.length = 0; }
    takeRecords() { return []; }
  };
  globalThis.matchMedia = query => ({
    matches: false, media: String(query), onchange: null,
    addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false; },
  });
  globalThis.fetch = async () => { throw new Error('Unexpected real fetch in a runtime unit test'); };
  globalThis.WebSocket = class WebSocket {
    constructor() { throw new Error('Unexpected real WebSocket in a runtime unit test'); }
  };
  globalThis.EventSource = class EventSource {
    constructor() { throw new Error('Unexpected real EventSource in a runtime unit test'); }
  };
  return { dom, window, document: window.document };
}

/** Reset the shared document body while keeping the same Document identity. */
export function freshBody(html = '<div id="app"></div>') {
  document.body.innerHTML = html;
  return document.body.firstElementChild;
}

/** Load the exact expression/DOM helpers emitted into generated components. */
export function installCompilerGlobals() {
  const path = fileURLToPath(new URL('./compiler-prelude.js', import.meta.url));
  const source = readFileSync(path, 'utf8').replace(/^export\s+/gm, '');
  vm.runInThisContext(source, { filename: path });
}

/** A fetch double that records calls and answers from a queue or a function. */
export function fakeFetch(...answers) {
  const calls = [];
  const fn = async (url, init) => {
    calls.push({ url, ...init });
    const next = answers.length > 1 ? answers.shift() : answers[0];
    const value = typeof next === 'function' ? await next(url, init) : next;
    if (value instanceof Error) throw value;
    return value.clone ? value.clone() : value;
  };
  fn.calls = calls;
  return fn;
}

export const jsonResponse = (body, init = {}) => new Response(JSON.stringify(body), {
  status: 200,
  headers: { 'content-type': 'application/json' },
  ...init,
});
