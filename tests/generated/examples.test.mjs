/**
 * Builds each bundled example with the real compiler and boots its entry module in jsdom.
 *
 * This is the end-to-end smoke test: if the emitted HTML points at a missing file or the generated
 * entry cannot mount, an example is broken for users even when unit tests pass.
 */
import assert from 'node:assert/strict';
import { join, resolve } from 'node:path';
import test from 'node:test';

import { exists, fixtureRoot, importSource, installDom, manifest, read, settle } from './support.mjs';

installDom();

const examples = manifest().examples;
const moduleScripts = html => [...html.matchAll(/<script[^>]*type="module"[^>]*>([\s\S]*?)<\/script>/g)].map(match => match[1]);
const localReferences = html => [...html.matchAll(/(?:src|href)="(\/[^"]*)"/g)].map(match => match[1]);
// Inline module entries import their bundle by absolute URL, the way a server would serve it.
const importedReferences = code => [...code.matchAll(/(?:from\s*|import\s*)["'](\/[^"']+)["']/g)].map(match => match[1]);

test('the fixture built at least one example', () => {
  assert.ok(examples.length > 0, 'no example builds were produced');
});

for (const example of examples) {
  test(`example ${example.name} ships resolvable assets`, () => {
    const indexPath = join(example.dir, 'index.html');
    if (!exists(indexPath)) return; // asset-only examples (for example animations) have no shell
    const html = read(indexPath);
    const references = [
      ...localReferences(html),
      ...moduleScripts(html).flatMap(importedReferences),
    ];
    assert.ok(references.length > 0, 'shell references at least one asset');
    for (const reference of references) {
      const target = resolve(example.dir, `.${reference}`);
      assert.ok(exists(target), `${example.name}: ${reference} is missing`);
    }
  });

  test(`example ${example.name} mounts its entry module`, async () => {
    const indexPath = join(example.dir, 'index.html');
    if (!exists(indexPath)) return;
    const html = read(indexPath);
    const scripts = moduleScripts(html);
    assert.ok(scripts.length > 0, 'shell has an inline module entry');

    document.body.innerHTML = '<div id="app"></div>';
    for (const code of scripts) {
      const replacements = {};
      for (const reference of [...localReferences(html), ...importedReferences(code)]) {
        replacements[reference] = resolve(example.dir, `.${reference}`);
      }
      await importSource(code, { dir: example.dir, replacements });
    }
    await settle(12);

    const app = document.querySelector('#app');
    assert.ok(app, 'shell keeps its mount point');
    assert.ok(app.children.length > 0, `${example.name}: entry rendered nothing`);
  });
}
