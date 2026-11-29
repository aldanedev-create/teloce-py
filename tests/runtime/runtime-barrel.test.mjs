// Snapshot the public exports of every runtime module and the barrel.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { installDom } from './helpers.mjs';

installDom();
const expected = JSON.parse(readFileSync(fileURLToPath(new URL('./runtime-exports.json', import.meta.url)), 'utf8'));

for (const [name, names] of Object.entries(expected)) {
  test(`exports snapshot: ${name}`, async () => {
    const module = await import(`../../src/teloce/runtime/${name}.js`);
    assert.deepEqual(Object.keys(module).sort(), names);
  });
}

test('runtime barrel re-exports every supported subsystem', async () => {
  const runtime = await import('../../src/teloce/runtime/runtime.js');
  for (const name of [
    'createSignal', 'createEffect', 'createComputed', 'reactive', 'batch',
    'createElement', 'createFor', 'createIf', 'createModel', 'createClass',
    'createComponent', 'createApp', 'defineAsyncComponent', 'defineProps',
    'renderSlot', 'emit', 'parseDelimited', 'createDataTable', 'HttpClient',
    'ActionClient', 'SocketClient',
  ]) {
    assert.equal(typeof runtime[name], 'function', `missing ${name}`);
  }
  assert.equal(typeof runtime.networkPlugin, 'object');
  assert.equal(typeof runtime.networkPlugin.install, 'function');
  assert.equal(typeof runtime.http.get, 'function');
  assert.equal(typeof runtime.action.call, 'function');
});
