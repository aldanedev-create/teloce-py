// Unit tests for component.js and the tiny contract modules.
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { installDom, freshBody } from './helpers.mjs';

installDom();
const { createComponent, createApp, defineAsyncComponent } = await import('../../src/teloce/runtime/component.js');
const { defineProps, validateProps } = await import('../../src/teloce/runtime/props.js');
const { renderSlot } = await import('../../src/teloce/runtime/slots.js');
const { emit } = await import('../../src/teloce/runtime/events.js');
const { onMounted, onUnmounted, onUpdated } = await import('../../src/teloce/runtime/lifecycle.js');

const settle = async () => { for (let i = 0; i < 16; i += 1) await Promise.resolve(); };
beforeEach(() => freshBody('<div id="app"></div>'));

test('createComponent: lifecycle, reactive render, props and unmount', async () => {
  const calls = [];
  const component = createComponent({
    data: () => ({ count: 0 }),
    beforeMount() { calls.push('beforeMount'); },
    mounted() { calls.push('mounted'); },
    updated() { calls.push('updated'); },
    beforeUnmount() { calls.push('beforeUnmount'); },
    unmounted() { calls.push('unmounted'); },
    render(state) {
      const node = document.createElement('p');
      node.textContent = String(state.count);
      return node;
    },
  }, { label: 'x' });
  const target = document.getElementById('app');
  assert.equal(component.mount(target), component);
  assert.equal(target.textContent, '0');
  assert.deepEqual(calls, ['beforeMount', 'updated', 'mounted']);
  component.state.count = 1;
  await settle();
  assert.equal(target.textContent, '1');
  component.updateProps({ label: 'y' });
  assert.equal(component.props.label, 'y');
  assert.equal(component.state.label, 'y');
  component.unmount();
  assert.equal(target.children.length, 0);
  assert.deepEqual(calls, ['beforeMount', 'updated', 'mounted', 'updated', 'beforeUnmount', 'unmounted']);
  assert.equal(component.unmount(), component);
  assert.throws(() => component.mount(null), /not found/);
});

test('createApp mounts a fresh instance with props', () => {
  const target = document.getElementById('app');
  const app = createApp({
    data: () => ({ label: 'default' }),
    render(state) { return document.createTextNode(state.label); },
  });
  const instance = app.mount(target, { label: 'provided' });
  assert.equal(target.textContent, 'provided');
  instance.unmount();
});

test('defineAsyncComponent shares a load, shows placeholders and ignores stale resolutions', async () => {
  let loads = 0;
  let resolveLoad;
  const asyncComponent = defineAsyncComponent(() => {
    loads += 1;
    return new Promise(resolve => { resolveLoad = resolve; });
  }, {
    loading: () => Object.assign(document.createElement('span'), { textContent: 'loading' }),
    error: () => Object.assign(document.createElement('span'), { textContent: 'error' }),
  });
  const first = document.createElement('div');
  const second = document.createElement('div');
  document.body.append(first, second);
  const mounted = asyncComponent.mount(first);
  await settle();
  assert.equal(first.textContent, 'loading');
  const mountedSecond = asyncComponent.mount(second);
  await settle();
  assert.equal(loads, 1);
  resolveLoad({ mount(target) { target.textContent = 'ready'; return { unmount() { target.replaceChildren(); } }; } });
  await mounted;
  await mountedSecond;
  assert.equal(first.textContent, '');
  assert.equal(second.textContent, 'ready');
  assert.ok(asyncComponent.loaded);
  asyncComponent.updateProps({ title: 'later' });
  asyncComponent.unmount();
  assert.equal(second.children.length, 0);
});

test('defineAsyncComponent retries failures and reports them', async () => {
  const seen = [];
  let attempts = 0;
  const asyncComponent = defineAsyncComponent(() => {
    attempts += 1;
    if (attempts === 1) return Promise.reject(new Error('offline'));
    return Promise.resolve({ mount(target) { target.textContent = 'recovered'; } });
  }, {
    error: () => Object.assign(document.createElement('span'), { textContent: 'error' }),
    onError: error => seen.push(error.message),
  });
  const target = document.getElementById('app');
  await assert.rejects(asyncComponent.mount(target), /offline/);
  assert.equal(target.textContent, 'error');
  await asyncComponent.mount(target);
  assert.equal(attempts, 2);
  assert.equal(target.textContent, 'recovered');
  assert.deepEqual(seen, ['offline']);
  asyncComponent.unmount();
  assert.throws(() => defineAsyncComponent(null), TypeError);
});

test('tiny contracts: props, slots, emit and lifecycle helpers', () => {
  const definition = defineProps({ title: String });
  assert.deepEqual(definition, { title: String });
  assert.equal(validateProps({ title: 'x' }, { title: { required: true } }).title, 'x');
  assert.throws(() => validateProps({}, { title: { required: true } }), /Missing required prop/);
  assert.equal(renderSlot({ default: () => ['node'] })[0], 'node');
  assert.deepEqual(renderSlot({}, 'missing', ['fallback']), ['fallback']);
  assert.equal(renderSlot({ named: () => 'text' }, 'named'), 'text');
  const received = [];
  const instance = { props: { onSave: value => received.push(value) } };
  emit(instance, 'save', 7);
  assert.deepEqual(received, [7]);
  assert.equal(emit({}, 'save'), undefined);
  assert.equal(onMounted(() => 1)(), 1);
  assert.equal(onUnmounted(() => 2)(), 2);
  assert.equal(onUpdated(() => 3)(), 3);
});
