// The development error overlay: what it shows, what it refuses to render as HTML, and how it behaves
// from the keyboard. Runs the real src/teloce/runtime/overlay.js under jsdom.
import assert from 'node:assert/strict';
import test, { afterEach } from 'node:test';

import { installDom } from './helpers.mjs';

installDom();
const { installErrorOverlay } = await import('../../src/teloce/runtime/overlay.js');

const host = () => document.querySelector('teloce-error-overlay');
const root = () => host().shadowRoot;
const text = selector => root().querySelector(selector)?.textContent ?? null;
const key = (name, extra = {}) => window.dispatchEvent(new KeyboardEvent('keydown', { key: name, cancelable: true, ...extra }));

let overlay;
afterEach(() => {
  overlay?.destroy();
  overlay = undefined;
});
const install = options => (overlay = installErrorOverlay(options));

test('starts hidden and returns the same instance when installed twice', () => {
  install();
  assert.equal(host().hidden, true);
  assert.equal(installErrorOverlay(), overlay);
  assert.equal(document.querySelectorAll('teloce-error-overlay').length, 1);
  assert.equal(overlay.count, 0);
});

test('shows a build error with its code, file and fix', () => {
  install();
  overlay.setBuildErrors([{ file: 'static/js/App.vel', message: 'Missing <template> section', code: 'E1001', suggestions: ['Add a template block'] }]);
  assert.equal(host().hidden, false);
  assert.equal(text('h1'), 'Build error');
  assert.equal(text('.message'), 'Missing <template> section');
  assert.equal(text('.tag'), 'E1001');
  assert.match(text('.meta'), /static\/js\/App\.vel/);
  assert.equal(text('.fix'), 'Fix: Add a template block');
  assert.equal(root().querySelector('.pager'), null, 'one error needs no pager');
});

test('an empty list clears build errors', () => {
  install();
  overlay.setBuildErrors([{ message: 'bad' }]);
  overlay.setBuildErrors([]);
  assert.equal(host().hidden, true);
  assert.equal(overlay.count, 0);
});

test('clearing build errors keeps runtime errors on screen', () => {
  install();
  overlay.setBuildErrors([{ message: 'build bad' }]);
  overlay.report({ message: 'runtime bad', component: 'App', phase: 'event' });
  overlay.setBuildErrors([]);
  assert.equal(host().hidden, false);
  assert.equal(overlay.count, 1);
  assert.equal(text('h1'), 'Runtime error');
});

test('error text is never parsed as HTML', () => {
  install();
  const hostile = '<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>';
  overlay.setBuildErrors([{ file: hostile, message: hostile, code: hostile, suggestions: [hostile], notes: [hostile] }]);
  overlay.report({ message: hostile, component: hostile, phase: hostile, expression: hostile, stack: hostile });
  for (let step = 0; step < 2; step += 1) {
    assert.equal(root().querySelectorAll('img, script').length, 0);
    assert.ok(root().textContent.includes('<img src=x'), 'the markup is shown as text');
    key('ArrowRight');
  }
  assert.equal(window.__xss, undefined);
});

test('pages through several errors with the arrow keys and the buttons', () => {
  install();
  overlay.setBuildErrors([{ message: 'first' }, { message: 'second' }, { message: 'third' }]);
  assert.equal(text('.pager'), '‹1 of 3›');
  assert.equal(root().querySelector('[data-action="prev"]').hasAttribute('disabled'), true);
  key('ArrowRight');
  assert.equal(text('.message'), 'second');
  root().querySelector('[data-action="next"]').click();
  assert.equal(text('.message'), 'third');
  assert.equal(root().querySelector('[data-action="next"]').hasAttribute('disabled'), true);
  key('ArrowLeft');
  assert.equal(text('.message'), 'second');
});

test('lists build errors before runtime errors, whichever arrived first', () => {
  install();
  overlay.report({ message: 'runtime first' });
  overlay.setBuildErrors([{ message: 'build second' }]);
  assert.equal(text('.message'), 'build second');
  assert.equal(text('.pager'), '‹1 of 2›');
});

test('caps how many build errors are held', () => {
  install();
  overlay.setBuildErrors(Array.from({ length: 50 }, (_, index) => ({ message: `error ${index}` })));
  assert.equal(overlay.count, 20);
});

test('shows a Teloce runtime error with its component, phase and expression', () => {
  install();
  window.dispatchEvent(new CustomEvent('teloce:error', {
    detail: { category: 'runtime', phase: 'expression', component: 'static/js/App.vel', message: 'x is not defined', expression: 'x + 1', line: 3, column: 7, filename: 'http://app.test/static/js/App.js', stack: 'Error: x\n    at a' },
  }));
  assert.equal(text('h1'), 'Runtime error');
  assert.equal(text('.message'), 'x is not defined');
  assert.equal(text('.meta'), 'static/js/App.vel · expression — near line 3, column 7 of the component source');
  assert.equal(text('.expr'), 'Expression: x + 1');
  assert.match(text('details pre'), /Error: x/);
  assert.ok(!text('.meta').includes('App.js'), 'the compiled module URL is not presented as the source file');
});

test('titles hydration and streaming errors by category', () => {
  install();
  overlay.report({ category: 'hydration', message: 'mismatch' });
  assert.equal(text('h1'), 'Hydration error');
  overlay.report({ category: 'ppr', message: 'boundary failed' });
  assert.equal(text('h1'), 'Streaming (PPR) error');
});

test('collapses an identical error into a counter', () => {
  install();
  const detail = { message: 'same', component: 'App', phase: 'event' };
  overlay.report(detail);
  overlay.report(detail);
  overlay.report(detail);
  assert.equal(overlay.count, 1);
  assert.equal(text('h1'), 'Runtime error (×3)');
});

test('catches uncaught errors with the browser position, and unhandled rejections', () => {
  install();
  window.dispatchEvent(new window.ErrorEvent('error', { message: 'boom', filename: 'http://app.test/a.js', lineno: 4, colno: 9, error: new Error('boom') }));
  assert.equal(text('.message'), 'boom');
  assert.equal(text('.meta'), 'uncaught — http://app.test/a.js:4:9');
  const rejection = new window.Event('unhandledrejection');
  rejection.reason = new Error('nope');
  window.dispatchEvent(rejection);
  assert.equal(overlay.count, 2);
  key('ArrowRight');
  assert.equal(text('.message'), 'nope');
});

test('captureGlobalErrors: false ignores global errors but still shows Teloce errors', () => {
  install({ captureGlobalErrors: false });
  window.dispatchEvent(new window.ErrorEvent('error', { message: 'ignored' }));
  assert.equal(overlay.count, 0);
  window.dispatchEvent(new CustomEvent('teloce:error', { detail: { message: 'shown' } }));
  assert.equal(overlay.count, 1);
});

test('Escape dismisses to a badge, the badge reopens, and a hidden overlay ignores Escape', () => {
  install();
  overlay.report({ message: 'one' });
  const escape = new KeyboardEvent('keydown', { key: 'Escape', cancelable: true });
  window.dispatchEvent(escape);
  assert.equal(escape.defaultPrevented, true);
  assert.equal(root().querySelector('.card'), null);
  assert.equal(text('.pill'), '⚠ 1 error');
  const later = new KeyboardEvent('keydown', { key: 'Escape', cancelable: true });
  window.dispatchEvent(later);
  assert.equal(later.defaultPrevented, false, 'a hidden overlay must not swallow the page\'s own Escape handling');
  root().querySelector('.pill').click();
  assert.equal(text('h1'), 'Runtime error');
});

test('a new distinct error reopens a dismissed overlay, a repeat does not', () => {
  install();
  overlay.report({ message: 'one' });
  overlay.dismiss();
  overlay.report({ message: 'one' });
  assert.equal(root().querySelector('.card'), null);
  overlay.report({ message: 'two' });
  assert.ok(root().querySelector('.card'));
});

test('moves focus into the dialog and restores it on dismiss', () => {
  install();
  const before = document.createElement('button');
  document.body.append(before);
  before.focus();
  overlay.report({ message: 'x' });
  assert.equal(root().activeElement?.getAttribute('data-action'), 'close');
  overlay.dismiss();
  assert.equal(document.activeElement, before);
  before.remove();
});

test('Tab wraps inside the dialog instead of escaping to the page', () => {
  install();
  overlay.setBuildErrors([{ message: 'a' }, { message: 'b' }]);
  assert.equal(root().activeElement.getAttribute('data-action'), 'close');
  const forward = new KeyboardEvent('keydown', { key: 'Tab', cancelable: true });
  window.dispatchEvent(forward);
  assert.equal(forward.defaultPrevented, true);
  assert.equal(root().activeElement.getAttribute('data-action'), 'next');
  const backward = new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, cancelable: true });
  window.dispatchEvent(backward);
  assert.equal(root().activeElement.getAttribute('data-action'), 'close');
});

test('truncates a huge message instead of rendering it whole', () => {
  install();
  overlay.report({ message: 'x'.repeat(50000) });
  assert.ok(text('.message').length < 9000);
});

test('tolerates malformed input without throwing into the page', () => {
  install();
  assert.doesNotThrow(() => overlay.setBuildErrors([null, 'plain string', 5, { message: { nested: true } }]));
  assert.doesNotThrow(() => overlay.report(undefined));
  assert.doesNotThrow(() => overlay.report('a string'));
  assert.doesNotThrow(() => overlay.setBuildErrors('not an array'));
});

test('destroy removes the element and every listener', () => {
  install();
  overlay.report({ message: 'x' });
  overlay.destroy();
  assert.equal(host(), null);
  window.dispatchEvent(new CustomEvent('teloce:error', { detail: { message: 'after' } }));
  assert.equal(host(), null, 'a destroyed overlay must not come back');
  overlay = undefined;
  const fresh = installErrorOverlay();
  assert.notEqual(fresh.count, undefined);
  fresh.destroy();
});
