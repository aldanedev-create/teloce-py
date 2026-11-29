/**
 * Executes the generated runtime helpers directly: the shared DOM patcher, the reactive proxy and
 * the safe expression evaluator that compiled templates depend on.
 */
import assert from 'node:assert/strict';
import { join } from 'node:path';
import test from 'node:test';

import { buildDir, importFile, installDom, settle, target } from './support.mjs';

installDom();

const prelude = await importFile(join(process.cwd(), 'tests/runtime/compiler-prelude.js'));
const runtime = await importFile(join(buildDir('dev'), 'static/teloce-runtime.js'));

test('__patch replaces children and disposes removed elements', () => {
  const parent = target();
  parent.innerHTML = '<p>old</p>';
  const removed = [];
  prelude.__patch(parent, '<span>new</span>', { onDispose: element => removed.push(element?.tagName) });
  assert.equal(parent.innerHTML, '<span>new</span>');
  assert.deepEqual(removed.filter(Boolean), ['P']);
});

test('__patch honours start and end markers', () => {
  const parent = target();
  parent.innerHTML = '<!--start--><em>stale</em><!--end--><b>keep</b>';
  const start = parent.firstChild;
  const end = parent.querySelector('b').previousSibling;
  const disposed = [];
  prelude.__patch(parent, '<i>fresh</i>', { start, end, onDispose: element => disposed.push(element?.tagName) });
  assert.equal(parent.innerHTML, '<!--start--><i>fresh</i><!--end--><b>keep</b>');
  assert.deepEqual(disposed.filter(Boolean), ['EM']);
});

test('__createReactive notifies on nested writes, deletes and array mutation', async () => {
  const seen = [];
  const state = prelude.__createReactive({ user: { name: 'ada' }, list: [1] }, () => seen.push('change'));
  state.user.name = 'grace';
  state.list.push(2);
  state.extra = true;
  delete state.extra;
  await settle();
  assert.equal(state.user.name, 'grace');
  assert.deepEqual(state.list, [1, 2]);
  assert.ok(seen.length >= 4, `expected notifications, saw ${seen.length}`);
});

test('__createReactive keeps primitives and unknown shapes intact', () => {
  const state = prelude.__createReactive({ count: 0, label: 'x', map: new Map() }, () => {});
  state.count = 5;
  assert.equal(state.count, 5);
  assert.equal(state.label, 'x');
  assert.ok(state.map instanceof Map);
});

test('safe evaluator handles expressions, filters and calls', () => {
  assert.equal(runtime.__safeEvaluate('1 + 2 * 3'), 7);
  assert.equal(runtime.__safeEvaluate('a > 1 ? "big" : "small"', { a: 2 }), 'big');
  assert.equal(runtime.__safeEvaluate('name.toUpperCase()', { name: 'ada' }), 'ADA');
  assert.equal(runtime.__safeEvaluate('items.length', { items: [1, 2] }), 2);
  assert.equal(runtime.__safeEvaluate('missing ?? "fallback"', {}), 'fallback');
});

test('safe evaluator refuses prototype and constructor access', () => {
  // Blocked members resolve to undefined rather than leaking the prototype chain.
  assert.equal(runtime.__safeEvaluate('constructor', {}), undefined);
  assert.equal(runtime.__safeEvaluate('prototype', {}), undefined);
  assert.equal(runtime.__safeEvaluate('a.constructor', { a: {} }), undefined);
  assert.equal(runtime.__safeEvaluate('a["__proto__"]', { a: {} }), undefined);
  assert.equal(runtime.__safeEvaluate('constructor.constructor', {}), undefined);
  assert.equal(runtime.__safeEvaluate('a.__proto__', { a: {} }), undefined);
  assert.equal(runtime.__safeEvaluate('toString', {}), undefined);
});

test('safe path assignment writes nested values and rejects prototype keys', () => {
  const scope = { user: { address: {} } };
  runtime.__setSafePath('user.name', 'ada', scope);
  assert.equal(scope.user.name, 'ada');
  runtime.__setSafePath('user.address.city', 'london', scope);
  assert.equal(scope.user.address.city, 'london');
  // Prototype keys are ignored, so no pollution reaches Object.prototype.
  runtime.__setSafePath('__proto__.polluted', true, scope);
  assert.equal({}.polluted, undefined);
  assert.equal(Object.prototype.polluted, undefined);
});

test('event expressions support assignment and increment', () => {
  const scope = { count: 1, flag: false };
  runtime.__runEventExpression('count++', scope);
  assert.equal(scope.count, 2);
  runtime.__runEventExpression('count += 5', scope);
  assert.equal(scope.count, 7);
  runtime.__runEventExpression('flag = true', scope);
  assert.equal(scope.flag, true);
});

test('compiled templates escape interpolation and block dangerous members', async () => {
  const { mount } = await importFile(join(buildDir('dev'), 'Security.js'));
  const reports = [];
  const stop = runtime.onTeloceError(report => reports.push(report));
  const element = target();
  const component = mount(element, { payload: 'constructor' });
  await settle();
  assert.equal(element.querySelector('p').textContent, 'constructor', 'a plain string is not evaluated');
  assert.equal(element.querySelector('span').getAttribute('title'), 'constructor');
  stop();
  component.unmount();
});
