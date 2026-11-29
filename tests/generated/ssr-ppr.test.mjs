/**
 * Executes the server-emitted hydration and PPR bootstrap scripts.
 *
 * `hydrate_script` and `ppr_bootstrap_script` produce inline module scripts; here the same source is
 * run in Node with the fixture modules substituted for the served URLs.
 */
import assert from 'node:assert/strict';
import { join } from 'node:path';
import test from 'node:test';

import { buildDir, fixtureRoot, importFile, importSource, installDom, read, settle } from './support.mjs';

installDom();

const scriptsDir = () => JSON.parse(read(join(fixtureRoot(), 'manifest.json'))).scripts;
const scriptBody = source => {
  const match = source.match(/<script([^>]*)>([\s\S]*?)<\/script>/);
  assert.ok(match, 'expected one inline module script');
  return { attributes: match[1], code: match[2] };
};
const securityModule = () => join(buildDir('dev'), 'Security.js');
const boundariesModule = () => join(process.cwd(), 'src/teloce/runtime/boundaries.js');
const runtime = await importFile(join(buildDir('dev'), 'static/teloce-runtime.js'));
const SERVER_MARKUP = '<main><p>server</p><span></span><div></div></main>';

test('serialized props cannot break out of the script element', () => {
  const props = read(join(scriptsDir(), 'props.json'));
  assert.ok(!props.includes('</script'), props);
  assert.ok(!props.includes('<!--'), props);
  assert.ok(!props.includes('\u2028'), 'line separator must be escaped');
  assert.match(props, /\\u003c/);
  assert.deepEqual(JSON.parse(props), { text: '</script><!--\u2028', count: 2 });
});

test('hydrate script is a nonce-guarded module that imports the component entry', () => {
  const { attributes, code } = scriptBody(read(join(scriptsDir(), 'hydrate.html')));
  assert.match(attributes, /type="module"/);
  assert.match(attributes, /nonce="abc123"/);
  assert.match(code, /import \{ hydrate \} from "\/static\/App\.js"/);
  assert.match(code, /hydrate\("#app",\{"text":/);
  assert.ok(!code.includes('</script'), 'payload stays escaped inside the script');
});

test('ppr bootstrap starts boundaries before adopting and hydrating', () => {
  const { attributes, code } = scriptBody(read(join(scriptsDir(), 'ppr.html')));
  assert.match(attributes, /type="module"/);
  assert.match(attributes, /nonce="abc123"/);
  assert.match(code, /import \{ startBoundaries, __teloceAdoptBoundaries \} from "\/boundaries\.js"/);
  const start = code.indexOf('startBoundaries()');
  const adopt = code.indexOf('__teloceAdoptBoundaries(document.querySelector("#app"))');
  const hydrate = code.indexOf('hydrate("#app"');
  assert.ok(start >= 0 && adopt > start && hydrate > adopt, code);
});

test('hydrate script adopts server markup against the emitted component module', async () => {
  document.body.innerHTML = `<div id="app">${SERVER_MARKUP}</div>`;
  const reports = [];
  const stop = runtime.onTeloceError(report => reports.push(report));
  const { code } = scriptBody(read(join(scriptsDir(), 'hydrate.html')));
  await importSource(code, {
    dir: scriptsDir(),
    replacements: { '/static/App.js': securityModule() },
  });
  await settle();
  stop();

  const app = document.querySelector('#app');
  assert.equal(app.querySelectorAll('main').length, 1, 'shell is reused, not duplicated');
  assert.equal(app.querySelectorAll('[data-teloce-resolved-title]').length, 1);
  assert.equal(app.querySelector('script'), null);
  assert.deepEqual(reports.filter(report => report.phase === 'hydrate'), [], 'no hydration mismatch');
});

test('ppr bootstrap adopts streamed payloads and hydrates the shell', async () => {
  document.body.innerHTML = `
    <div id="app">${SERVER_MARKUP}</div>
    <section data-teloce-defer="hero" data-teloce-defer-state="pending">
      <template data-teloce-defer-fallback><p>loading</p></template>
    </section>
    <template data-teloce-flush="hero"><p>streamed payload</p></template>`;

  const { code } = scriptBody(read(join(scriptsDir(), 'ppr.html')));
  await importSource(code, {
    dir: scriptsDir(),
    replacements: {
      '/static/App.js': securityModule(),
      '/boundaries.js': boundariesModule(),
    },
  });
  await settle();

  const boundary = document.querySelector('[data-teloce-defer="hero"]');
  assert.equal(boundary.getAttribute('data-teloce-defer-state'), 'settled');
  assert.equal(boundary.querySelector('p').textContent, 'streamed payload');
  assert.equal(document.querySelector('template[data-teloce-flush]'), null, 'payload template is consumed');
  assert.equal(document.querySelector('#app').querySelectorAll('main').length, 1);
});
