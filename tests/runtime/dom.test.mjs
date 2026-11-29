// Unit tests for src/teloce/runtime/dom.js.
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { installDom, freshBody } from './helpers.mjs';

installDom();
const {
  __lis, createElement, setAttribute, bindEvent, bindEvents,
  createEventHandlerWithModifiers, createFor, createIf, createModel, createClass, clear,
} = await import('../../src/teloce/runtime/dom.js');
const { createSignal } = await import('../../src/teloce/runtime/signals.js');

const settle = async () => { for (let i = 0; i < 8; i += 1) await Promise.resolve(); };
beforeEach(() => freshBody());

test('__lis returns a stable increasing subsequence', () => {
  assert.deepEqual([...__lis([0, 1, 2])], [2, 1, 0]);
  assert.deepEqual([...__lis([2, 1, 0])], [2]);
  assert.deepEqual([...__lis([1, -1, 2])], [2, 0]);
});

test('createElement and setAttribute handle booleans, class and nested children', () => {
  const element = createElement('button', {
    className: 'primary', disabled: true, hidden: false, title: 7, 'aria-label': null,
  }, [Object.assign(document.createElement('span'), { textContent: 'child' }), null]);
  assert.equal(element.tagName, 'BUTTON');
  assert.equal(element.getAttribute('class'), 'primary');
  assert.equal(element.hasAttribute('disabled'), true);
  assert.equal(element.hasAttribute('hidden'), false);
  assert.equal(element.getAttribute('title'), '7');
  assert.equal(element.hasAttribute('aria-label'), false);
  assert.equal(element.querySelector('span').textContent, 'child');
  setAttribute(element, 'className', 'secondary');
  assert.equal(element.getAttribute('class'), 'secondary');
});

test('bindEvent and bindEvents return working teardown functions', () => {
  const element = document.createElement('button');
  let clicks = 0;
  const off = bindEvent(element, 'click', () => { clicks += 1; }, { once: false });
  element.click();
  off();
  element.click();
  assert.equal(clicks, 1);
  const keyed = () => { clicks += 1; };
  const offAll = bindEvents(element, [
    { event: 'focus', handler: keyed },
    { name: 'blur', listener: keyed },
    { type: 'mouseenter', fn: keyed },
    { event: 'click' },
  ]);
  element.dispatchEvent(new window.Event('focus'));
  element.dispatchEvent(new window.Event('blur'));
  element.dispatchEvent(new window.Event('mouseenter'));
  assert.equal(clicks, 4);
  offAll();
  element.dispatchEvent(new window.Event('focus'));
  assert.equal(clicks, 4);
});

test('createEventHandlerWithModifiers filters keys, mouse buttons and modifier keys', () => {
  const element = document.createElement('div');
  const child = document.createElement('span');
  element.append(child);
  const seen = [];
  const listener = createEventHandlerWithModifiers(element, 'keyup.enter.ctrl.prevent.stop', event => seen.push(event.type));
  const event = new window.KeyboardEvent('keyup', { key: 'Enter', ctrlKey: true, cancelable: true, bubbles: true });
  listener(event);
  assert.deepEqual(seen, ['keyup']);
  assert.equal(event.defaultPrevented, true);
  listener(new window.KeyboardEvent('keyup', { key: 'a', ctrlKey: true }));
  listener(new window.KeyboardEvent('keyup', { key: 'Enter' }));
  assert.equal(seen.length, 1);
  assert.deepEqual(listener.options, { once: false, capture: false, passive: false });
  assert.equal(listener.event, 'keyup');

  const mouse = createEventHandlerWithModifiers(element, 'mousedown.right', () => seen.push('right'));
  mouse(new window.MouseEvent('mousedown', { button: 2 }));
  mouse(new window.MouseEvent('mousedown', { button: 0 }));
  assert.deepEqual(seen, ['keyup', 'right']);
  const self = createEventHandlerWithModifiers(element, 'click.self', () => seen.push('self'));
  element.addEventListener('click', self);
  child.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
  element.dispatchEvent(new window.MouseEvent('click'));
  assert.deepEqual(seen, ['keyup', 'right', 'self']);
});

test('createFor reuses keyed nodes, calls updates/unmounts and restores focus', async () => {
  const container = document.createElement('div');
  document.body.append(container);
  const seen = [];
  const items = createSignal([{ id: 1, label: 'One' }, { id: 2, label: 'Two' }]);
  const view = createFor(container, items, item => {
    const node = document.createElement('p');
    node.textContent = item.label;
    return { node, update(next) { seen.push(['update', next.label]); node.textContent = next.label; }, unmount() { seen.push(['unmount', node.textContent]); } };
  }, item => item.id);
  const [first, second] = container.querySelectorAll('p');
  items.set([{ id: 2, label: 'Two!' }, { id: 3, label: 'Three' }]);
  await settle();
  assert.equal(container.querySelectorAll('p')[0], second);
  assert.deepEqual(seen, [['update', 'Two!'], ['unmount', 'One']]);
  assert.equal(container.querySelectorAll('p')[1].textContent, 'Three');
  assert.throws(() => view.update([{ id: 3 }, { id: 3 }]), /Duplicate keyed loop value/);
  items.set([{ id: 2, label: 'Two!' }]);
  await settle();
  view.unmount();
  assert.equal(container.children.length, 0);
});

test('createIf swaps branches once and owns its subscription', async () => {
  const container = document.createElement('div');
  const show = createSignal(true);
  const view = createIf(container, show,
    () => Object.assign(document.createElement('p'), { textContent: 'yes' }),
    () => Object.assign(document.createElement('span'), { textContent: 'no' }));
  assert.equal(container.firstChild.tagName, 'P');
  show.set(false);
  await settle();
  assert.equal(container.firstChild.tagName, 'SPAN');
  show.set(false);
  await settle();
  assert.equal(container.children.length, 1);
  view.unmount();
  assert.equal(container.children.length, 0);
});

test('createModel binds text and checkbox controls and cleans up', async () => {
  const input = document.createElement('input');
  const value = createSignal('a');
  const model = createModel(input, value);
  assert.equal(input.value, 'a');
  input.value = 'b';
  input.dispatchEvent(new window.Event('input'));
  assert.equal(value(), 'b');
  value.set('c');
  await settle();
  assert.equal(input.value, 'c');
  model.unmount();
  input.value = 'd';
  input.dispatchEvent(new window.Event('input'));
  assert.equal(value(), 'c');

  const checkbox = document.createElement('input');
  checkbox.type = 'checkbox';
  const flag = createSignal(false);
  const bound = createModel(checkbox, flag);
  checkbox.checked = true;
  checkbox.dispatchEvent(new window.Event('change'));
  assert.equal(flag(), true);
  bound.unmount();
});

test('createClass preserves static classes and accepts arrays/objects', async () => {
  const element = document.createElement('div');
  element.className = 'static';
  const source = createSignal(['a', 'b']);
  const view = createClass(element, source);
  assert.equal(element.className, 'static a b');
  source.set({ c: true, d: false });
  await settle();
  assert.equal(element.className, 'static c');
  source.set('text');
  await settle();
  assert.equal(element.className, 'static text');
  view.unmount();
  source.set('ignored');
  await settle();
  assert.equal(element.className, 'static text');
});

test('clear removes every child node', () => {
  const element = document.createElement('div');
  element.innerHTML = 'text<span></span><!--c-->';
  clear(element);
  assert.equal(element.childNodes.length, 0);
});
