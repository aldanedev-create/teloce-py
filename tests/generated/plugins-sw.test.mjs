/**
 * Executes the PWA plugin output: the service worker, the registration module and the plugin index.
 *
 * The service worker is a classic script that expects a worker global scope, so it runs inside a
 * `self`/`caches`/`fetch` harness instead of jsdom.
 */
import assert from 'node:assert/strict';
import { join } from 'node:path';
import test from 'node:test';

import { exists, fixtureRoot, importFile, installDom, read, settle } from './support.mjs';

installDom();

const pwaDir = () => join(JSON.parse(read(join(fixtureRoot(), 'manifest.json'))).pwa, 'teloce-plugins');
const swSource = () => read(join(pwaDir(), 'sw.js'));
const swConstant = name => {
  const source = swSource();
  const literal = source.match(new RegExp(`const ${name}="([^"]*)"`));
  if (literal) return literal[1];
  const composed = source.match(new RegExp(`const ${name}=PREFIX\\+"([^"]*)"`));
  assert.ok(composed, `service worker should define ${name}`);
  return `${swConstant('PREFIX')}${composed[1]}`;
};

function loadServiceWorker({ keys = [], cached = null, fetchImpl } = {}) {
  const handlers = {};
  const added = [];
  const deleted = [];
  let skipped = 0;
  const cache = {
    add: async url => {
      added.push(url);
    },
    match: async () => cached,
  };
  const caches = {
    open: async () => cache,
    match: async () => cached,
    keys: async () => keys,
    delete: async name => {
      deleted.push(name);
      return true;
    },
  };
  const responses = [];
  class FakeResponse {
    constructor(body, init) {
      this.body = body;
      this.status = init?.status ?? 200;
    }
  }
  const fetchCalls = [];
  const fetch = async request => {
    fetchCalls.push(request);
    if (fetchImpl) return fetchImpl(request);
    return new FakeResponse('network', { status: 200 });
  };
  const self = {
    location: { origin: 'https://app.test' },
    addEventListener: (type, handler) => {
      handlers[type] = handler;
    },
    skipWaiting: () => {
      skipped += 1;
    },
  };
  // eslint-disable-next-line no-new-func
  new Function('self', 'caches', 'fetch', 'Response', swSource())(self, caches, fetch, FakeResponse);
  return {
    handlers, added, deleted, caches, responses, fetchCalls,
    get skipped() {
      return skipped;
    },
    event(type, request) {
      let responded;
      let waited;
      handlers[type]({
        request,
        waitUntil: promise => {
          waited = promise;
        },
        respondWith: promise => {
          responded = promise;
        },
      });
      return { responded, waited };
    },
  };
}

test('service worker registers install, activate, message and fetch handlers', () => {
  const worker = loadServiceWorker();
  assert.deepEqual(Object.keys(worker.handlers).sort(), ['activate', 'fetch', 'install', 'message']);
});

test('install precaches the offline page and every build asset', async () => {
  const worker = loadServiceWorker();
  const { waited } = worker.event('install', {});
  await waited;
  const offline = swConstant('OFFLINE');
  assert.equal(worker.added[0], offline, 'offline page is precached first');
  assert.ok(worker.added.includes('/static/App.js'));
  assert.ok(worker.added.includes('/static/teloce-plugins/pwa.js'));
  assert.equal(new Set(worker.added).size, worker.added.length, 'no duplicate precache entries');
});

test('activate deletes only stale caches with the same prefix', async () => {
  const prefix = swConstant('PREFIX');
  const current = swConstant('CACHE');
  const worker = loadServiceWorker({ keys: [`${prefix}old`, current, 'unrelated-cache'] });
  const { waited } = worker.event('activate', {});
  await waited;
  assert.deepEqual(worker.deleted, [`${prefix}old`]);
});

test('message handler skips waiting only for the documented message type', () => {
  const worker = loadServiceWorker();
  worker.handlers.message({ data: { type: 'TELOCE_SKIP_WAITING' } });
  assert.equal(worker.skipped, 1);
  worker.handlers.message({ data: { type: 'something-else' } });
  worker.handlers.message({ data: null });
  assert.equal(worker.skipped, 1);
});

test('fetch ignores non-GET, cross-origin and query-string requests', () => {
  const worker = loadServiceWorker();
  const origin = 'https://app.test';
  assert.equal(worker.event('fetch', { method: 'POST', mode: 'cors', url: `${origin}/static/App.js` }).responded, undefined);
  assert.equal(worker.event('fetch', { method: 'GET', mode: 'cors', url: 'https://cdn.test/static/App.js' }).responded, undefined);
  assert.equal(worker.event('fetch', { method: 'GET', mode: 'cors', url: `${origin}/static/App.js?v=2` }).responded, undefined);
});

test('fetch serves known assets cache-first and falls back to the network', async () => {
  const cached = { fromCache: true };
  const worker = loadServiceWorker({ cached });
  const hit = worker.event('fetch', { method: 'GET', mode: 'cors', url: 'https://app.test/static/App.js' });
  assert.equal(await hit.responded, cached);
  assert.deepEqual(worker.fetchCalls, [], 'a cache hit avoids the network');

  const miss = loadServiceWorker();
  const response = await miss.event('fetch', { method: 'GET', mode: 'cors', url: 'https://app.test/static/App.js' }).responded;
  assert.equal(response.body, 'network');
});

test('navigations fall back to the offline page when the network fails', async () => {
  const worker = loadServiceWorker({
    fetchImpl: async () => {
      throw new Error('offline');
    },
    cached: { offline: true },
  });
  const { responded } = worker.event('fetch', { method: 'GET', mode: 'navigate', url: 'https://app.test/dashboard' });
  assert.deepEqual(await responded, { offline: true });
});

test('navigations return a 503 when neither network nor offline page exist', async () => {
  const worker = loadServiceWorker({
    fetchImpl: async () => {
      throw new Error('offline');
    },
    cached: null,
  });
  const { responded } = worker.event('fetch', { method: 'GET', mode: 'navigate', url: 'https://app.test/dashboard' });
  const response = await responded;
  assert.equal(response.status, 503);
});

test('manifest and offline page describe an installable app', () => {
  const manifest = JSON.parse(read(join(pwaDir(), 'manifest.webmanifest')));
  assert.equal(manifest.name, 'Fixture App');
  assert.equal(manifest.start_url, '/');
  assert.equal(manifest.display, 'standalone');
  assert.ok(manifest.icons.length >= 2);
  for (const icon of manifest.icons) {
    assert.ok(exists(join(pwaDir(), icon.src)), `${icon.src} should exist`);
  }
  const offline = read(join(pwaDir(), 'offline.html'));
  assert.match(offline, /<h1>You are offline<\/h1>/);
  assert.ok(!/https?:\/\//.test(offline), 'offline page must not depend on the network');
});

test('plugin index installs the PWA and exposes it on the global', async () => {
  const registered = [];
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    writable: true,
    value: { serviceWorker: { register: async url => { registered.push(url); return { addEventListener() {}, installing: null, waiting: null }; } } },
  });
  Object.defineProperty(globalThis, 'location', { configurable: true, writable: true, value: { origin: 'null' } });
  document.head.innerHTML = '';

  const index = await importFile(join(pwaDir(), 'index.js'));
  const api = await index.installPlugins();
  await settle();
  assert.equal(globalThis.telocePlugins, api);
  assert.ok(api.pwa, 'install exposes a pwa promise');
  assert.equal(registered.length, 1);
  assert.match(registered[0], /sw\.js$/);
  assert.ok(document.querySelector('link[rel="manifest"]'), 'manifest link is added when missing');
  assert.equal(document.querySelectorAll('link[rel="manifest"]').length, 1, 'manifest link is added once');
});

test('connectPlugins subscribes to router changes and can unsubscribe', async () => {
  const index = await importFile(join(pwaDir(), 'index.js'));
  const calls = [];
  const api = {
    head: { set: value => calls.push(['head', value]) },
    accessibility: { announce: title => calls.push(['announce', title]) },
  };
  let hook;
  let stopped = 0;
  const router = {
    afterEach: fn => {
      hook = fn;
      return () => {
        stopped += 1;
      };
    },
  };
  const stop = index.connectPlugins(api, router);
  hook({ path: '/about' });
  assert.deepEqual(calls, [['head', {}], ['announce', '']]);
  stop();
  assert.equal(stopped, 1);
  assert.equal(index.connectPlugins(api, {})(), undefined, 'missing router yields a no-op disposer');
});

test('registerPwa is opt-out and same-origin only', async () => {
  const pwa = await importFile(join(pwaDir(), 'pwa.js'));
  assert.equal(await pwa.registerPwa({ enabled: false }), null, 'disabled plugin does nothing');

  Object.defineProperty(globalThis, 'location', { configurable: true, writable: true, value: { origin: 'https://other.test' } });
  await assert.rejects(() => pwa.registerPwa({ enabled: true }), /same-origin/);
});

test('registerPwa wraps scope failures with an actionable message', async () => {
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    writable: true,
    value: {
      serviceWorker: {
        register: async () => {
          throw new Error('The path is not under the scope');
        },
      },
    },
  });
  Object.defineProperty(globalThis, 'location', { configurable: true, writable: true, value: { origin: 'null' } });
  const pwa = await importFile(join(pwaDir(), 'pwa.js'));
  await assert.rejects(
    () => pwa.registerPwa({ enabled: true, scope: '/' }),
    /Service-Worker-Allowed/,
  );
});

test('registerPwa reports updates only when a worker already controls the page', async () => {
  const listeners = {};
  const messages = [];
  const registration = {
    waiting: { postMessage: message => messages.push(message) },
    installing: null,
    active: null,
    addEventListener: (type, handler) => {
      listeners[type] = handler;
    },
    removeEventListener: () => {},
    update: async () => {},
  };
  const navigatorStub = {
    serviceWorker: {
      register: async () => registration,
      controller: null,
    },
  };
  Object.defineProperty(globalThis, 'navigator', { configurable: true, writable: true, value: navigatorStub });
  Object.defineProperty(globalThis, 'location', { configurable: true, writable: true, value: { origin: 'null' } });

  const updates = [];
  document.addEventListener('teloce:pwa-update', event => updates.push(event.detail));

  const pwa = await importFile(join(pwaDir(), 'pwa.js'));
  const handle = await pwa.registerPwa({ enabled: true });
  assert.equal(handle.updateAvailable, false, 'first install is not an update');
  assert.deepEqual(updates, []);

  navigatorStub.serviceWorker.controller = {};
  assert.equal(handle.updateAvailable, true);
  handle.activateUpdate();
  assert.deepEqual(messages, [{ type: 'TELOCE_SKIP_WAITING' }]);
  handle.destroy();
});
