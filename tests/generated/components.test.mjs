/**
 * Executes the component modules the Python compiler emits, in all three build modes.
 *
 * These are not unit tests of the runtime (see `tests/runtime`); they assert that generated
 * output is loadable, mounts, reacts, hydrates and disposes.
 */
import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

import { buildDir, exists, importFile, installDom, manifest, read, settle, stubFetch, target } from './support.mjs';

installDom();

const modes = ['dev', 'prod', 'memory'];
const runtime = await importFile(join(buildDir('dev'), 'static/teloce-runtime.js'));

test('every build mode emits the same component API', async () => {
  for (const mode of modes) {
    const module = await importFile(join(buildDir(mode), 'Simple.js'));
    assert.deepEqual(Object.keys(module).sort(), ['createApp', 'default', 'hydrate', 'hydrateBoundary', 'mount'], mode);
    assert.equal(module.default.name, 'Simple', mode);
    assert.equal(module.createApp, module.mount, mode);
  }
});

test('mounted component renders state, reacts to events and cleans up', async () => {
  const { mount } = await importFile(join(buildDir('dev'), 'Simple.js'));
  const element = target();
  const component = mount(element);
  assert.equal(element.querySelector('p').textContent, '1');
  assert.equal(element.querySelector('button').textContent, 'add');

  element.querySelector('button').click();
  await settle();
  assert.equal(element.querySelector('p').textContent, '2');
  assert.equal(component.state.count, 2);

  component.unmount();
  assert.equal(element.innerHTML, '');
});

test('production build hashes assets and keeps a stable alias', async () => {
  const dir = buildDir('prod');
  const files = readdirSync(dir);
  const hashed = files.filter(name => /^Simple\.[0-9a-f]{8}\.js$/.test(name));
  assert.equal(hashed.length, 1, files.join(','));
  assert.ok(files.includes('Simple.js'));

  const alias = read(join(dir, 'Simple.js'));
  assert.match(alias, new RegExp(`export\\s*\\*\\s*from\\s*["']\\./${hashed[0].replace('.', '\\.')}["']`), alias);
  assert.match(read(join(dir, hashed[0])), /\bmount\b/, 'the release module still exports mount');

  const dev = read(join(buildDir('dev'), 'Simple.js'));
  const prod = read(join(dir, hashed[0]));
  assert.match(dev, /dev: true/);
  assert.match(prod, /dev:(!1| ?false)/, 'release builds disable development diagnostics');
  // The bundler only owns its entry graph; every other component module is
  // minified on its own, so release output never ships authored formatting.
  assert.ok(!prod.includes('export const mount'), 'non-entry modules are minified');
  assert.ok(prod.split('\n').length <= 2, `minified module keeps one statement line: ${prod.slice(0, 120)}`);
  assert.ok(prod.length < dev.length, 'minified module is smaller than the dev module');
});

test('in-memory build emits the same release module as the on-disk build', async () => {
  const memoryDir = buildDir('memory');
  const memoryManifest = JSON.parse(read(join(memoryDir, 'manifest.json')));
  const memoryTarget = memoryManifest.asset_map['Simple.js'];
  assert.ok(exists(join(memoryDir, memoryTarget)), `in-memory alias points at ${memoryTarget}`);

  const prodDir = buildDir('prod');
  const hashed = readdirSync(prodDir).find(name => /^Simple\.[0-9a-f]{8}\.js$/.test(name));
  const memory = read(join(memoryDir, memoryTarget));
  const prod = read(join(prodDir, hashed));

  assert.match(memory, /dev:(!1| ?false)/, 'in-memory output is a release build');
  assert.match(read(join(memoryDir, 'Simple.js')), /export/, 'in-memory alias re-exports the hashed module');
  // The only intended difference is the hashed runtime specifier.
  const normalize = code => code
    .replace(/\/\/# sourceMappingURL=\S+/g, '')
    .replace(/teloce-runtime\.[0-9a-f]{8}\.js/g, 'teloce-runtime.js');
  assert.equal(normalize(memory), normalize(prod));
});

test('documented directives render without runtime diagnostics', async () => {
  const reports = [];
  const stop = runtime.onTeloceError(report => reports.push(report));
  const calls = stubFetch({ total: 3 });
  const warnings = [];
  const originalWarn = console.warn;
  console.warn = (...args) => warnings.push(args.join(' '));

  const { mount } = await importFile(join(buildDir('dev'), 'Directives.js'));
  const element = target();
  const component = mount(element, { title: 'Matrix title' });
  await settle();

  try {
    assert.equal(element.querySelector('h1').textContent, 'Matrix title');
    assert.equal(element.querySelector('p[data-teloce-resolved-text]').textContent, 'hello');
    assert.ok(element.querySelector('[data-teloce-resolved-html] b'), 'v-html renders trusted markup');
    assert.ok(element.textContent.includes('visible'));
    assert.ok(!element.textContent.includes('hidden'));

    const rows = [...element.querySelectorAll('ul li')];
    assert.deepEqual(rows.map(row => row.textContent), ['0:one', '1:two']);
    assert.deepEqual(rows.map(row => row.getAttribute('data-teloce-key')), ['1', '2']);
    assert.ok(element.textContent.includes('onetwo'), '<for> renders both entries');

    assert.deepEqual(
      [...element.querySelectorAll('input[data-teloce-model]')].map(input => input.getAttribute('data-teloce-model')),
      ['name', 'name', 'checked'],
    );

    const increment = element.querySelector('button[data-teloce-event-click="increment"]');
    increment.click();
    await settle();
    assert.equal(component.state.version, 2);
    assert.equal(element.querySelector('[data-teloce-memo]').textContent, '2');

    assert.ok(element.querySelector('div.active'), 'object class binding applies');
    assert.notEqual(element.querySelector('[data-teloce-resolved-show]').style.display, 'none');
    assert.ok(element.querySelector('article[data-teloce-step-active]'));

    const annotation = element.querySelector('aside.teloce-chart-annotation');
    assert.equal(annotation.textContent, 'peak');
    assert.equal(annotation.getAttribute('role'), 'note');

    assert.ok(calls.some(call => call.url === '/api/summary'), 'poll fetches its endpoint');
    assert.deepEqual(component.state.summary, { total: 3 });

    const table = element.querySelector('.teloce-data-table');
    assert.equal(table.querySelectorAll('tbody tr').length, 2);
    assert.equal(table.querySelector('th button').textContent, 'Name');
    assert.ok(table.querySelector('input[type="search"]'));

    const virtual = element.querySelector('[data-teloce-virtual-for]');
    assert.equal(virtual.querySelectorAll('.teloce-virtual-content > div').length, 1);
    assert.equal(virtual.querySelector('.teloce-virtual-content > div').textContent, 'row');

    assert.deepEqual(reports.filter(report => report.phase === 'expression'), [], 'no expression diagnostics');
    assert.deepEqual(warnings.filter(message => message.includes('expression error')), []);
  } finally {
    component.unmount();
    stop();
    console.warn = originalWarn;
  }
  assert.equal(element.innerHTML, '');
});

test('use: actions receive the node and are disposed on unmount', async () => {
  const focused = [];
  let disposed = 0;
  globalThis.autofocus = node => {
    focused.push(node);
    return () => {
      disposed += 1;
    };
  };
  try {
    const { mount } = await importFile(join(buildDir('dev'), 'Directives.js'));
    const element = target();
    const component = mount(element);
    await settle();
    const input = element.querySelector('input[use\\:autofocus], input[use:autofocus]') || element.querySelector('input');
    assert.equal(focused.length, 1, 'action ran once');
    assert.equal(focused[0], input, 'action received the authored node');
    component.unmount();
    assert.equal(disposed, 1, 'cleanup ran on unmount');
  } finally {
    delete globalThis.autofocus;
  }
});

test('a local <script> import is emitted next to the module in every build mode', async () => {
  for (const mode of modes) {
    assert.ok(exists(join(buildDir(mode), 'actions.js')), `${mode} emits the imported local module`);
  }
  for (const mode of modes) {
    const { mount } = await importFile(join(buildDir(mode), 'Imports.js'));
    const element = target();
    const component = mount(element);
    await settle();
    const button = element.querySelector('button');
    assert.equal(button.dataset.localFocus, 'local', `${mode} ran the imported action`);
    component.unmount();
    assert.equal(button.dataset.localFocusCleaned, '1', `${mode} disposed the imported action`);
  }
});

test('actions declared on the component run bound to the instance', async () => {
  for (const mode of modes) {
    const { mount } = await importFile(join(buildDir(mode), 'Imports.js'));
    const element = target();
    const component = mount(element);
    await settle();
    const input = element.querySelector('input');
    assert.equal(input.dataset.focused, '1', `${mode} ran the declared action`);
    assert.equal(component.state.focused, 1, `${mode} bound the action to the component state`);
    assert.equal(input.dataset.params, '{"select":true}', `${mode} passed the authored params`);
    component.unmount();
    assert.equal(input.dataset.disposed, '1', `${mode} disposed the declared action`);
  }
});

test('hydrate adopts existing server markup instead of duplicating it', async () => {
  const { hydrate } = await importFile(join(buildDir('dev'), 'Security.js'));
  const element = target();
  element.innerHTML = '<main><p>server</p><span></span><div></div></main>';
  const component = hydrate(element, { payload: 'hydrated value' });
  await settle();
  assert.equal(element.querySelectorAll('main').length, 1);
  assert.equal(element.querySelector('p').textContent, 'hydrated value');
  assert.equal(element.querySelector('span').getAttribute('title'), 'hydrated value');
  component.unmount();
});

test('hydrateBoundary rejects unknown deferred boundaries', async () => {
  const { hydrateBoundary } = await importFile(join(buildDir('dev'), 'Simple.js'));
  assert.throws(() => hydrateBoundary('missing', target()), /Unknown deferred boundary: missing/);
});

test('interpolation and attribute bindings escape hostile payloads', async () => {
  const { mount } = await importFile(join(buildDir('dev'), 'Security.js'));
  const payload = '</script><!--\u2028<img src=x onerror="window.pwned=1">';
  const element = target();
  const component = mount(element, { payload });
  await settle();

  assert.equal(element.querySelector('p').textContent, payload, 'text interpolation is literal');
  assert.equal(element.querySelector('span').getAttribute('title'), payload, 'attribute value is literal');
  assert.equal(element.querySelector('img'), null, 'v-html strips injected elements');
  assert.equal(globalThis.pwned, undefined, 'no injected script ran');
  assert.equal(element.querySelectorAll('script').length, 0);
  component.unmount();
});

test('declared props fall back to their defaults', async () => {
  const { mount } = await importFile(join(buildDir('dev'), 'Directives.js'));
  const element = target();
  const component = mount(element);
  await settle();
  assert.equal(element.querySelector('h1').textContent, 'Matrix');
  component.unmount();
});

test('build manifests stay consistent with emitted files', async () => {
  for (const mode of modes) {
    const dir = buildDir(mode);
    const buildManifest = JSON.parse(read(join(dir, 'manifest.json')));
    assert.equal(buildManifest.failed, 0, mode);
    for (const file of buildManifest.files) {
      assert.ok(readdirSync(dir).length > 0);
      const path = join(dir, file.output);
      assert.ok(read(path).length > 0, `${mode}: ${file.output} is empty`);
    }
    for (const component of Object.values(buildManifest.components)) {
      assert.ok(read(join(dir, component.js)).includes('export'), `${mode}: ${component.js} exports something`);
    }
  }
  assert.equal(manifest().builds.dev, buildDir('dev'));
});
