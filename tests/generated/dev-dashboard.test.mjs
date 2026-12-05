/**
 * Executes the development-mode browser scripts the CLI serves: the HMR client and the debug
 * dashboard. Both are embedded as strings in Python, so this catches syntax and DOM-contract drift.
 */
import assert from 'node:assert/strict';
import { join } from 'node:path';
import test from 'node:test';

import { fixtureRoot, installDom, read, settle } from './support.mjs';

installDom();

const scriptsDir = () => JSON.parse(read(join(fixtureRoot(), 'manifest.json'))).scripts;
const devClient = () => read(join(scriptsDir(), 'dev-client.js'));
const dashboard = () => read(join(scriptsDir(), 'dashboard.js'));

function runDevClient({ webSocket = true } = {}) {
  const sockets = [];
  const sources = [];
  const reloads = [];
  class FakeWebSocket {
    constructor(url) {
      this.url = url;
      sockets.push(this);
    }
  }
  class FakeEventSource {
    constructor(url) {
      this.url = url;
      this.listeners = {};
      sources.push(this);
    }
    addEventListener(type, listener) {
      (this.listeners[type] ||= []).push(listener);
    }
  }
  const window = { __teloce_hmr_reload: null };
  if (webSocket) window.WebSocket = FakeWebSocket;
  const location = {
    protocol: 'https:',
    host: 'app.test',
    reload: () => reloads.push('reload'),
  };
  // eslint-disable-next-line no-new-func
  new Function('window', 'location', 'WebSocket', 'EventSource', devClient())(
    window, location, FakeWebSocket, FakeEventSource,
  );
  return { sockets, sources, reloads, window };
}

test('dev client connects to the HMR websocket on a secure origin', () => {
  const { sockets } = runDevClient();
  assert.equal(sockets.length, 1);
  assert.equal(sockets[0].url, 'wss://app.test/__teloce_hmr');
});

test('dev client reloads through the HMR registry when one exists', async () => {
  const { sockets, window, reloads } = runDevClient();
  let called = 0;
  window.__teloce_hmr_reload = async () => {
    called += 1;
  };
  sockets[0].onmessage({ data: 'change' });
  await settle();
  assert.equal(called, 1);
  assert.deepEqual(reloads, [], 'the hard reload is only a fallback');
});

test('dev client falls back to a full reload when hot updates fail', async () => {
  const { sockets, window, reloads } = runDevClient();
  window.__teloce_hmr_reload = async () => {
    throw new Error('hot update failed');
  };
  sockets[0].onmessage({ data: 'change' });
  await settle();
  assert.deepEqual(reloads, ['reload']);
});

test('dev client ignores the server keepalive ping instead of reloading', async () => {
  // The server sends "ping" every 15s on an idle socket. Treating it as a reload signal made every
  // idle page reload itself, which would also wipe the error overlay.
  const { sockets, window, reloads } = runDevClient();
  let called = 0;
  window.__teloce_hmr_reload = async () => {
    called += 1;
  };
  sockets[0].onmessage({ data: 'ping' });
  await settle();
  assert.equal(called, 0);
  assert.deepEqual(reloads, []);
});

function stubFetch(payload) {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return { json: async () => payload };
  };
  return { calls, restore: () => { globalThis.fetch = original; } };
}

test('dev client shows a pushed build error without reloading the page', async () => {
  const { sockets, window, reloads } = runDevClient();
  const shown = [];
  window.__teloceOverlay = { setBuildErrors: errors => shown.push(errors), clear: () => shown.push('clear') };
  let hot = 0;
  window.__teloce_hmr_reload = async () => { hot += 1; };
  const fetchStub = stubFetch({ errors: [{ message: 'bad' }] });
  try {
    sockets[0].onmessage({ data: 'build-error' });
    await settle();
  } finally {
    fetchStub.restore();
  }
  assert.equal(fetchStub.calls.length, 1);
  assert.equal(fetchStub.calls[0].url, '/__teloce_errors');
  assert.deepEqual(fetchStub.calls[0].init, { cache: 'no-store' });
  assert.deepEqual(shown, [[{ message: 'bad' }]]);
  assert.equal(hot, 0);
  assert.deepEqual(reloads, []);
});

test('dev client clears the overlay before it reloads', async () => {
  const { sockets, window } = runDevClient();
  const order = [];
  window.__teloceOverlay = { clear: () => order.push('clear'), setBuildErrors: () => order.push('set') };
  window.__teloce_hmr_reload = async () => { order.push('reload'); };
  sockets[0].onmessage({ data: 'reload' });
  await settle();
  assert.deepEqual(order, ['clear', 'reload']);
});

test('dev client does nothing about build errors when the overlay is not loaded', async () => {
  const { sockets } = runDevClient();
  const fetchStub = stubFetch({ errors: [{ message: 'bad' }] });
  try {
    sockets[0].onmessage({ data: 'build-error' });
    await settle();
  } finally {
    fetchStub.restore();
  }
  assert.equal(fetchStub.calls.length, 0);
});

test('dev client survives a failed or malformed errors response', async () => {
  const { sockets, window } = runDevClient();
  const shown = [];
  window.__teloceOverlay = { setBuildErrors: errors => shown.push(errors), clear() {} };
  const original = globalThis.fetch;
  try {
    globalThis.fetch = async () => { throw new Error('network down'); };
    sockets[0].onmessage({ data: 'build-error' });
    await settle();
    globalThis.fetch = async () => ({ json: async () => null });
    sockets[0].onmessage({ data: 'build-error' });
    await settle();
  } finally {
    globalThis.fetch = original;
  }
  assert.deepEqual(shown, [[]], 'a null body clears, a network failure changes nothing');
});

test('dev client exposes a sync hook for the overlay bootstrap', async () => {
  const { window } = runDevClient();
  const shown = [];
  window.__teloceOverlay = { setBuildErrors: errors => shown.push(errors), clear() {} };
  const fetchStub = stubFetch({ errors: [{ message: 'at startup' }] });
  try {
    window.__teloce_sync_errors();
    await settle();
  } finally {
    fetchStub.restore();
  }
  assert.deepEqual(shown, [[{ message: 'at startup' }]]);
});

test('dev client handles build errors on the EventSource fallback too', async () => {
  const { sources, window } = runDevClient({ webSocket: false });
  assert.equal(sources[0].listeners['build-error'].length, 1);
  assert.equal(sources[0].listeners.reload.length, 1);
  const shown = [];
  window.__teloceOverlay = { setBuildErrors: errors => shown.push(errors), clear() {} };
  const fetchStub = stubFetch({ errors: [{ message: 'sse' }] });
  try {
    sources[0].listeners['build-error'][0]();
    await settle();
  } finally {
    fetchStub.restore();
  }
  assert.deepEqual(shown, [[{ message: 'sse' }]]);
});

test('dev client downgrades to EventSource when the websocket errors', () => {
  const { sockets, sources } = runDevClient();
  sockets[0].onerror(new Error('blocked'));
  assert.equal(sources.length, 1);
  assert.equal(sources[0].url, '/__teloce_hmr');
  assert.equal(sources[0].listeners.reload.length, 1);
});

test('dev client uses EventSource directly without websocket support', () => {
  const { sockets, sources } = runDevClient({ webSocket: false });
  assert.deepEqual(sockets, []);
  assert.equal(sources.length, 1);
  assert.equal(sources[0].listeners.reload.length, 1);
});

const DASHBOARD_HTML = `
  <p id="subtitle"></p><div id="metrics"></div><div id="project"></div>
  <div id="diagnostics"></div><button id="refresh">refresh</button>`;

function runDashboard(fetchImpl) {
  document.body.innerHTML = DASHBOARD_HTML;
  const calls = [];
  const fetch = async url => {
    calls.push(url);
    return fetchImpl(url);
  };
  // eslint-disable-next-line no-new-func
  new Function('document', 'fetch', dashboard())(document, fetch);
  return calls;
}

const json = payload => ({ ok: true, json: async () => payload });

const PROJECT = {
  name: '<b>Fixture</b>',
  version: '9.9.9',
  root: '/tmp/<script>alert(1)</script>',
  python: '3.11.1',
  platform: 'linux',
  static_dir: 'static',
  templates_dir: null,
};

const DIAGNOSTICS = {
  total: 2,
  passed: 1,
  errors: 1,
  warnings: 1,
  results: [
    { file: 'Good.vel', success: true, errors: [], warnings: [] },
    { file: 'Bad.vel', success: false, errors: [{ message: '<img src=x onerror=alert(1)>' }], warnings: [{ message: 'warn' }] },
  ],
};

test('dashboard renders metrics, project details and diagnostics', async () => {
  const calls = runDashboard(url => json(url.includes('project') ? PROJECT : DIAGNOSTICS));
  await settle();

  assert.match(document.querySelector('#subtitle').textContent, /Fixture/);
  assert.match(document.querySelector('#subtitle').textContent, /9\.9\.9/);

  const metrics = document.querySelector('#metrics');
  assert.equal(metrics.querySelectorAll('.panel').length, 4);
  assert.equal(metrics.querySelectorAll('.metric.bad').length, 1, 'only the error metric is flagged');

  assert.match(document.querySelector('#project').innerHTML, /Python/);
  assert.equal(document.querySelectorAll('#project script').length, 0, 'project values are escaped');
  assert.match(document.querySelector('#project').innerHTML, /&lt;script&gt;/);

  const rows = document.querySelectorAll('#diagnostics tbody tr');
  assert.equal(rows.length, 2);
  assert.ok(rows[0].querySelector('.ok'));
  assert.ok(rows[1].querySelector('.bad'));
  assert.equal(document.querySelectorAll('#diagnostics img').length, 0, 'diagnostic messages are escaped');
  assert.match(document.querySelector('#diagnostics').innerHTML, /&lt;img/);

  assert.deepEqual(calls.sort(), ['/api/diagnostics', '/api/project']);
});

test('dashboard reports an empty project state', async () => {
  runDashboard(url => json(url.includes('project') ? PROJECT : { ...DIAGNOSTICS, total: 0, results: [] }));
  await settle();
  assert.match(document.querySelector('#diagnostics').textContent, /No \.vel components were discovered/);
});

test('dashboard surfaces fetch failures instead of leaving a blank panel', async () => {
  runDashboard(() => {
    throw new Error('offline');
  });
  await settle();
  assert.match(document.querySelector('#diagnostics').textContent, /Dashboard error: offline/);
});

test('dashboard refresh button reloads both endpoints', async () => {
  const calls = runDashboard(url => json(url.includes('project') ? PROJECT : DIAGNOSTICS));
  await settle();
  const initial = calls.length;
  document.querySelector('#refresh').click();
  await settle();
  assert.ok(calls.length > initial, 'refresh re-runs the queries');
});
