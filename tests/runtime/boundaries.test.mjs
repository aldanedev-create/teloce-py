// Unit tests for the PPR boundary protocol in src/teloce/runtime/boundaries.js.
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { installDom, freshBody } from './helpers.mjs';

installDom();
const {
  __teloceBoundary,
  __teloceShowFallback,
  __teloceApplyPayload,
  __teloceHydrateBoundary,
  __teloceFlushBoundaries,
  __teloceAdoptBoundaries,
  registerBoundary,
  startBoundaries,
} = await import('../../src/teloce/runtime/boundaries.js');

const boundary = (id, state = 'pending', props = '{}', body = '') => {
  const element = document.createElement('div');
  element.setAttribute('data-teloce-defer', id);
  element.setAttribute('data-teloce-defer-state', state);
  element.innerHTML = `<script type="application/json" data-teloce-defer-props>${props}</script>${body}`;
  document.body.append(element);
  return element;
};
const payload = (id, content, attrs = '') => {
  const template = document.createElement('template');
  template.setAttribute('data-teloce-flush', id);
  if (attrs) template.setAttribute(attrs, '');
  template.innerHTML = content;
  document.body.append(template);
  return template;
};
const events = () => {
  const seen = [];
  const listener = event => seen.push(event.detail);
  window.addEventListener('teloce:error', listener);
  return { seen, stop: () => window.removeEventListener('teloce:error', listener) };
};

beforeEach(() => {
  freshBody();
  delete globalThis.__teloceBoundariesStarted;
});

test('boundary lookup and fallback rendering are scoped to the matching id', () => {
  const first = boundary('one', 'pending', '{"a":1}', '<template data-teloce-defer-fallback><p>fallback</p></template>');
  const second = boundary('two', 'settled', '{}', '<p>settled</p>');
  assert.equal(__teloceBoundary('one'), first);
  assert.equal(__teloceBoundary('two'), second);
  assert.equal(__teloceBoundary('missing'), null);
  __teloceShowFallback(first);
  assert.equal(first.querySelector('p').textContent, 'fallback');
  assert.equal(first.querySelector('[data-teloce-defer-props]'), null);
  assert.equal(first.getAttribute('data-teloce-defer-props'), '{"a":1}');
  __teloceShowFallback(second); // settled boundaries are untouched
  assert.equal(second.querySelector('p').textContent, 'settled');
});

test('applyPayload is idempotent and handles settled, error and hidden states', () => {
  const element = boundary('apply', 'pending');
  const first = payload('apply-x', '<p>one</p>');
  assert.equal(__teloceApplyPayload(element, first), true);
  assert.equal(element.getAttribute('data-teloce-defer-state'), 'settled');
  assert.equal(element.querySelector('p').textContent, 'one');
  assert.equal(__teloceApplyPayload(element, first), false);

  const errorBoundary = boundary('apply-error', 'pending');
  const error = payload('apply-error-x', '<p>failed</p>', 'data-teloce-defer-error');
  __teloceApplyPayload(errorBoundary, error);
  assert.equal(errorBoundary.getAttribute('data-teloce-defer-state'), 'error');
  assert.equal(errorBoundary.querySelector('p').textContent, 'failed');

  const hiddenBoundary = boundary('apply-hidden', 'pending');
  const hidden = payload('apply-hidden-x', '<p>hidden</p>', 'data-teloce-defer-hidden');
  __teloceApplyPayload(hiddenBoundary, hidden);
  assert.equal(hiddenBoundary.hidden, true);
  assert.equal(hiddenBoundary.children.length, 0);
});

test('hydrate waits for a settled boundary and a registered hydrator', () => {
  const element = boundary('hydrate-late', 'pending');
  payload('hydrate-late', '<p>ready</p>');
  assert.equal(__teloceHydrateBoundary('hydrate-late'), false);
  __teloceFlushBoundaries();
  assert.equal(element.getAttribute('data-teloce-defer-state'), 'settled');
  assert.equal(__teloceHydrateBoundary('hydrate-late'), false); // no hydrator yet

  const calls = [];
  registerBoundary('hydrate-late', (props, node) => calls.push([props, node]));
  assert.deepEqual(calls, [[{}, element]]);
  assert.equal(element.getAttribute('data-teloce-defer-hydrated'), '1');
  assert.equal(__teloceHydrateBoundary('hydrate-late'), false); // no double hydration
  registerBoundary('hydrate-late', () => calls.push(['second']));
  assert.equal(calls.length, 1);
});

test('payload arriving before registration is claimed once across a flush', () => {
  const element = boundary('early', 'pending', '{"page":4}');
  payload('early', '<p>payload</p>');
  const seen = [];
  registerBoundary('early', props => seen.push(props));
  __teloceFlushBoundaries();
  assert.deepEqual(seen, [{ page: 4 }]);
  assert.equal(element.querySelector('p').textContent, 'payload');
  assert.equal(document.querySelectorAll('template[data-teloce-flush]').length, 0);
  assert.equal(element.getAttribute('data-teloce-defer-props'), null);
});

test('late props blocks override shell props before hydration', () => {
  const element = boundary('late-props', 'pending', '{"old":true}');
  payload('late-props', '<p>payload</p>');
  const late = document.createElement('script');
  late.setAttribute('data-teloce-flush-props', 'late-props');
  late.textContent = '{"new":true}';
  document.body.append(late);
  const seen = [];
  registerBoundary('late-props', props => seen.push(props));
  assert.deepEqual(seen, [{ new: true }]);
  assert.equal(late.isConnected, false);
});

test('invalid props and throwing hydrators are reported without hydrating twice', () => {
  const reports = events();
  const bad = boundary('bad-props', 'settled', '{not json}');
  registerBoundary('bad-props', () => { throw new Error('should not run'); });
  assert.equal(bad.hasAttribute('data-teloce-defer-hydrated'), false);
  assert.equal(reports.seen.length, 1);
  assert.match(reports.seen[0].message, /not JSON/);

  const throwing = boundary('throwing', 'settled');
  let attempts = 0;
  registerBoundary('throwing', () => { attempts += 1; throw new Error('mount failed'); });
  assert.equal(attempts, 1);
  assert.equal(reports.seen.length, 2);
  assert.equal(reports.seen[1].message, 'mount failed');
  reports.stop();
});

test('unknown streamed ids are reported and the inert template is removed', () => {
  const reports = events();
  const orphan = payload('nowhere-x', '<p>ignored</p>');
  __teloceFlushBoundaries();
  assert.equal(orphan.isConnected, false);
  assert.equal(reports.seen.length, 1);
  assert.match(reports.seen[0].message, /has no element/);
  reports.stop();
});

test('adoptBoundaries claims final markup before shell hydration and is idempotent', () => {
  const element = boundary('adopt', 'pending');
  const early = payload('adopt', '<p>final</p>');
  __teloceAdoptBoundaries(document.body);
  assert.equal(early.isConnected, false);
  assert.equal(element.querySelector('p').textContent, 'final');
  payload('adopt', '<p>late</p>');
  __teloceAdoptBoundaries(document.body); // same root is not revisited
  assert.equal(element.querySelector('p').textContent, 'final');
});

test('startBoundaries marks boundaries, shows fallbacks, flushes payloads and is idempotent', () => {
  const element = boundary('start', 'pending', '{"id":7}', '<template data-teloce-defer-fallback><p>fallback</p></template>');
  const early = payload('start', '<p>payload</p>');
  const seen = [];
  registerBoundary('start', props => seen.push(props));
  startBoundaries();
  startBoundaries();
  assert.equal(element.getAttribute('data-teloce-ssr-boundary'), '');
  assert.equal(element.querySelector('p').textContent, 'payload');
  assert.equal(early.isConnected, false);
  assert.deepEqual(seen, [{ id: 7 }]);
});

test('startBoundaries waits for DOMContentLoaded when the document is loading', () => {
  Object.defineProperty(document, 'readyState', { value: 'loading', configurable: true });
  const element = boundary('loading', 'pending', '{}', '<template data-teloce-defer-fallback><p>fallback</p></template>');
  startBoundaries();
  assert.equal(element.querySelector('template[data-teloce-defer-fallback]') !== null, true);
  document.dispatchEvent(new window.Event('DOMContentLoaded'));
  assert.equal(element.querySelector('p').textContent, 'fallback');
  Object.defineProperty(document, 'readyState', { value: 'complete', configurable: true });
});
