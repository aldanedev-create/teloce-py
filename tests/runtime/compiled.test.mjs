// Unit tests for src/teloce/runtime/compiled.js using the exact compiler helper runtime.
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { installDom, installCompilerGlobals, freshBody } from './helpers.mjs';

installDom();
installCompilerGlobals();
const {
  __teloceCreateCompiledComponent: create,
  __teloceLazy,
  onTeloceError,
  reportTeloceError,
} = await import('../../src/teloce/runtime/compiled.js');

const settle = async () => { for (let i = 0; i < 8; i += 1) await Promise.resolve(); };
const host = (html = '') => {
  const element = document.createElement('div');
  element.innerHTML = html;
  document.body.append(element);
  return element;
};

beforeEach(() => {
  freshBody();
  delete globalThis.teloce;
  delete globalThis.__teloceLiveAdapters;
  delete globalThis.__teloceBoundariesStarted;
  Object.defineProperty(document, 'hidden', { value: false, configurable: true });
});

test('diagnostics: listeners are isolated and window events carry the report', () => {
  const seen = [];
  const throwing = onTeloceError(() => { throw new Error('reporter'); });
  const good = onTeloceError(report => seen.push(report));
  const windowErrors = [];
  window.addEventListener('teloce:error', event => windowErrors.push(event.detail));
  const report = reportTeloceError({ message: 'cross-realm', stack: 'source stack' }, { phase: 'event' });
  assert.equal(report.message, 'cross-realm');
  assert.equal(report.stack, 'source stack');
  assert.equal(seen.length, 1);
  assert.equal(windowErrors.at(-1).message, 'cross-realm');
  throwing(); good();
  reportTeloceError('later');
  assert.equal(seen.length, 1);
});

test('expressions: bindings, filters and blocked member access are safe', async () => {
  const component = create({
    data: () => ({ name: 'ada', count: 2, secret: { value: 'hidden' } }),
  }, {
    template: '<p data-teloce-bind-text="name | upper"></p>'
      + '<span data-teloce-bind-text="count + 1"></span>'
      + '<em data-teloce-bind-text="secret.constructor"></em>',
    filters: { upper: value => String(value).toUpperCase() },
  });
  const target = host();
  component.mount(target);
  assert.equal(target.querySelector('p').textContent, 'ADA');
  assert.equal(target.querySelector('span').textContent, '3');
  assert.equal(target.querySelector('em').textContent, '');
  assert.equal(String(globalThis).includes('hidden'), false);
  component.unmount();
});

test('bindings: class, style, attrs, html sanitization and boolean attributes', async () => {
  const component = create({
    data: () => ({
      active: true,
      html: '<b>safe</b><script>window.pwned=1</script><a href="javascript:alert(1)">bad</a>',
      link: 'javascript:alert(1)',
    }),
  }, {
    template: '<div data-teloce-bind-class="{active:true}"></div>'
      + '<p data-teloce-bind-style="{color:\'red\'}"></p>'
      + '<a data-teloce-bind-attrs="$attrs">link</a>'
      + '<section data-teloce-bind-html="html"></section>'
      + '<span data-teloce-bind-href="link"></span>'
      + '<button data-teloce-bind-disabled="active">x</button>',
    props: { $attrs: { title: 'ok', onmouseover: 'bad', 'data-secret': 'no' } },
  });
  const target = host();
  component.mount(target);
  assert.match(target.querySelector('div').className, /active/);
  assert.equal(target.querySelector('p').style.color, 'red');
  assert.equal(target.querySelector('a').getAttribute('onmouseover'), null);
  assert.equal(target.querySelector('a').getAttribute('data-secret'), 'no');
  assert.equal(target.querySelector('section script'), null);
  assert.equal(target.querySelector('section a').getAttribute('href'), null);
  assert.equal(target.querySelector('span').hasAttribute('href'), false);
  assert.equal(target.querySelector('button').disabled, true);
  component.unmount();
});

test('events: expressions, method handlers and modifiers', async () => {
  const calls = [];
  const component = create({
    data: () => ({ count: 0 }),
    methods: {
      record(payload) { calls.push(payload?.type ?? payload); },
    },
  }, {
    template: '<button data-teloce-event-click="count++">add</button>'
      + '<input data-teloce-event-keyup.enter="count = count + 10">'
      + '<span data-teloce-event-notify="record"></span>'
      + '<button data-teloce-event-click.once.prevent="record">once</button>',
  });
  const target = host();
  component.mount(target);
  const [add, keyup, notify, once] = target.querySelectorAll('button, input, span');
  add.click();
  assert.equal(component.state.count, 1);
  keyup.dispatchEvent(new window.KeyboardEvent('keyup', { key: 'a' }));
  assert.equal(component.state.count, 1);
  keyup.dispatchEvent(new window.KeyboardEvent('keyup', { key: 'Enter' }));
  assert.equal(component.state.count, 11);
  notify.dispatchEvent(new window.CustomEvent('teloce:notify', { detail: 'payload' }));
  assert.deepEqual(calls, ['payload']);
  once.click(); once.click();
  assert.deepEqual(calls, ['payload', 0]); // jsdom MouseEvent.detail for a synthetic click
  component.unmount();
  add.click();
  assert.equal(component.state.count, 11);
});

test('v-model: input, checkbox array, radio, select and lazy select watcher teardown', async () => {
  const component = create({
    data: () => ({ name: 'start', tags: ['a'], choice: 'b', pick: 'x', options: ['a', 'b'] }),
  }, {
    template: '<input v-model="name">'
      + '<input type="checkbox" value="a" v-model="tags">'
      + '<input type="checkbox" value="b" v-model="tags">'
      + '<input type="radio" name="pick" value="x" v-model="pick">'
      + '<input type="radio" name="pick" value="y" v-model="pick">'
      + '<select v-model="choice"><for item="item" in="options"><option value="{{ item }}">{{ item }}</option></for></select>',
  });
  const target = host();
  component.mount(target);
  const [input, checkboxA, checkboxB, radioX, radioY, select] = target.querySelectorAll('input, select');
  assert.equal(input.value, 'start');
  input.value = 'typed';
  input.dispatchEvent(new window.Event('input'));
  assert.equal(component.state.name, 'typed');

  assert.equal(checkboxA.checked, true);
  checkboxB.checked = true;
  checkboxB.dispatchEvent(new window.Event('change'));
  assert.deepEqual(component.state.tags, ['a', 'b']);
  checkboxA.checked = false;
  checkboxA.dispatchEvent(new window.Event('change'));
  assert.deepEqual(component.state.tags, ['b']);

  radioY.checked = true;
  radioY.dispatchEvent(new window.Event('change'));
  assert.equal(component.state.pick, 'y');
  radioX.dispatchEvent(new window.Event('change'));
  assert.equal(component.state.pick, 'y');

  assert.equal(select.value, 'b');
  component.state.choice = 'a';
  component.update();
  assert.equal(select.value, 'a');
  component.state.options = ['a', 'b', 'c'];
  component.state.choice = 'c';
  component.update();
  await settle();
  const freshSelect = target.querySelector('select');
  assert.equal(freshSelect.value, 'c');
  const watcher = freshSelect.__teloceSelectWatcher;
  assert.ok(watcher);
  const originalDisconnect = watcher.disconnect.bind(watcher);
  let disconnected = false;
  watcher.disconnect = () => { disconnected = true; originalDisconnect(); };
  component.unmount();
  assert.equal(disconnected, true);
  freshSelect.value = 'a';
  assert.equal(component.state.choice, 'c');
});

test('v-model modifiers trim/number and composition are honored', () => {
  const component = create({ data: () => ({ text: '', amount: 0 }) }, {
    template: '<input data-teloce-model="text" data-teloce-model-modifiers="trim">'
      + '<input data-teloce-model="amount" data-teloce-model-modifiers="number">',
  });
  const target = host();
  component.mount(target);
  const [text, amount] = target.querySelectorAll('input');
  text.value = '  padded  ';
  text.dispatchEvent(new window.Event('input'));
  assert.equal(component.state.text, 'padded');
  amount.value = '12.5';
  amount.dispatchEvent(new window.Event('input'));
  assert.equal(component.state.amount, 12.5);
  text.dispatchEvent(new window.CompositionEvent('compositionstart'));
  text.value = 'uncommitted';
  text.dispatchEvent(new window.Event('input'));
  assert.equal(component.state.text, 'padded');
  text.dispatchEvent(new window.CompositionEvent('compositionend'));
  assert.equal(component.state.text, 'uncommitted');
  component.unmount();
});

test('custom directives: mount, update, destroy and removal cleanup', async () => {
  const events = [];
  globalThis.teloce = {
    directives: {
      mark: {
        mounted(element, context) {
          events.push(['mount', context.value, context.modifiers.join('.')]);
          return {
            update(next) { events.push(['update', next.value]); },
            destroy() { events.push(['destroy']); },
          };
        },
      },
    },
  };
  const component = create({ data: () => ({ value: 1, show: true }) }, {
    template: '<if condition="show"><span v-mark.first="value">x</span><else><span>other</span></if>',
  });
  const target = host();
  component.mount(target);
  assert.deepEqual(events[0], ['mount', 1, 'first']);
  component.state.value = 2;
  component.update();
  await settle();
  assert.deepEqual(events.at(-1), ['update', 2]);
  component.state.show = false;
  component.update();
  await settle();
  assert.deepEqual(events.at(-1), ['destroy']);
  component.unmount();
});

test('actions declared on the definition run bound to state and are not shadowed', async () => {
  const seen = [];
  const component = create({
    data: () => ({ clicks: 0 }),
    actions: {
      declared(element, params) {
        this.clicks += 1;
        seen.push(['declared', params, this.clicks, element.tagName]);
        return () => { seen.push(['destroy']); };
      },
    },
  }, {
    template: '<span use:declared="1">x</span>',
    // The compiler emits an entry for every name the template uses; an
    // unresolved module reference must not hide the declared action.
    actions: { declared: undefined },
  });
  const target = host();
  component.mount(target);
  assert.deepEqual(seen, [['declared', 1, 1, 'SPAN']]);
  assert.equal(component.state.clicks, 1);
  component.unmount();
  assert.deepEqual(seen.at(-1), ['destroy']);
});

test('use: actions update with parameters and always destroy on unmount', async () => {
  const events = [];
  const component = create({ data: () => ({ value: 1 }) }, {
    template: '<span use:focusPanel="value">x</span>',
    actions: {
      focusPanel(element, params) {
        events.push(['mount', params]);
        return {
          update(next) { events.push(['update', next]); },
          destroy() { events.push(['destroy']); },
        };
      },
    },
  });
  const target = host();
  component.mount(target);
  assert.deepEqual(events, [['mount', 1]]);
  component.state.value = 2;
  component.update();
  await settle();
  assert.deepEqual(events.at(-1), ['update', 2]);
  component.unmount();
  assert.deepEqual(events.at(-1), ['destroy']);
});

test('v-scrolly: later steps, keyboard activation, observer cleanup and queued callbacks', async () => {
  let observerCallback;
  let observed = 0;
  let disconnected = 0;
  globalThis.IntersectionObserver = class {
    constructor(callback) { observerCallback = callback; }
    observe() { observed += 1; }
    disconnect() { disconnected += 1; }
  };
  const fired = [];
  const component = create({}, {
    template: '<section data-teloce-scrolly><p v-step="one">one</p><p v-step="two">two</p></section>',
  });
  const target = host();
  component.mount(target);
  const section = target.querySelector('section');
  const steps = [...section.querySelectorAll('p')];
  target.addEventListener('teloce:step', event => fired.push(event.detail.name));
  assert.equal(section.getAttribute('data-teloce-active-step'), 'one');
  steps[1].dispatchEvent(new window.FocusEvent('focus'));
  assert.equal(section.getAttribute('data-teloce-active-step'), 'two');
  assert.deepEqual(fired, ['two']); // the initial activation happened during mount

  const late = document.createElement('p');
  late.setAttribute('v-step', 'three');
  section.append(late);
  await settle();
  assert.equal(observed, 5); // initial two plus the rebound three-step set
  observerCallback([{ isIntersecting: true, intersectionRatio: 0.9, target: late }]);
  assert.equal(section.getAttribute('data-teloce-active-step'), 'three');

  component.unmount();
  assert.equal(disconnected, 2); // the first observer was replaced when the late step arrived
  observerCallback([{ isIntersecting: true, intersectionRatio: 1, target: steps[0] }]);
  assert.equal(section.getAttribute('data-teloce-active-step'), 'three');
});

test('chart annotation: writes plain text and removes its managed node on cleanup', () => {
  const component = create({
    data: () => ({ annotation: { text: 'Peak', x: 20, position: 'bottom', target: 'point' } }),
  }, { template: '<div data-teloce-chart-annotation="annotation"></div>' });
  const target = host();
  component.mount(target);
  const aside = target.querySelector('aside.teloce-chart-annotation');
  assert.equal(aside.textContent, 'Peak');
  assert.equal(aside.dataset.target, 'point');
  assert.equal(aside.style.bottom, '0.75rem');
  component.unmount();
  assert.equal(target.querySelector('aside'), null);
});

test('poll: fetches, applies payload and stops after unmount', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  let calls = 0;
  globalThis.fetch = async () => {
    calls += 1;
    return { ok: true, json: async () => ({ value: calls }) };
  };
  const component = create({ data: () => ({ result: null }) }, {
    template: '<div poll="/api" poll-target="result" interval="1000"></div>',
  });
  const target = host();
  component.mount(target);
  t.mock.timers.tick(0);
  await settle();
  assert.equal(component.state.result.value, 1);
  t.mock.timers.tick(1000);
  await settle();
  assert.equal(calls, 2);
  component.unmount();
  t.mock.timers.tick(3000);
  await settle();
  assert.equal(calls, 2);
});

test('transitions: enter and exit hooks run with parsed options', async () => {
  const animations = [];
  globalThis.Element.prototype.animate = function animate(frames, options) {
    animations.push({ element: this, frames, options });
    return { finished: Promise.resolve() };
  };
  const component = create({
    data: () => ({ show: true }),
    transitions: {
      demo(node, options) {
        animations.push({ custom: true, duration: options.duration });
        return node.animate([{ opacity: 0 }, { opacity: 1 }], { duration: options.duration });
      },
    },
  }, {
    template: '<if condition="show"><p data-teloce-in="demo: { duration: 12 }" data-teloce-out="fade">hello</p></if>',
  });
  const target = host();
  component.mount(target);
  assert.ok(animations.some(entry => entry.custom && entry.duration === 12));
  component.state.show = false;
  component.update();
  await settle();
  assert.ok(animations.some(entry => entry.element?.hasAttribute('data-teloce-out')));
  component.unmount();
  delete globalThis.Element.prototype.animate;
});

test('keyed lists: rows are reused and row locals feed bindings', async () => {
  const component = create({
    data: () => ({ items: [{ id: 1, label: 'One' }, { id: 2, label: 'Two' }] }),
  }, {
    template: '<ul><for key="item.id" item="item" index="i" in="items">'
      + '<li data-teloce-key="{{ item.id }}" data-teloce-bind-text="i + \':\' + item.label"></li></for></ul>',
  });
  const target = host();
  component.mount(target);
  const [first, second] = target.querySelectorAll('li');
  assert.deepEqual([first.textContent, second.textContent], ['0:One', '1:Two']);
  component.state.items.reverse();
  component.update();
  await settle();
  assert.equal(target.querySelectorAll('li')[0], second);
  assert.equal(target.querySelectorAll('li')[0].textContent, '0:Two');
  component.unmount();
});

test('lifecycle: hooks fire in order for mount, update and unmount', () => {
  const calls = [];
  const component = create({
    data: () => ({ count: 0 }),
    beforeCreate() { calls.push('beforeCreate'); },
    created() { calls.push('created'); },
    beforeMount() { calls.push('beforeMount'); },
    mounted() { calls.push('mounted'); },
    activated() { calls.push('activated'); },
    beforeUpdate() { calls.push('beforeUpdate'); },
    updated() { calls.push('updated'); },
    deactivated() { calls.push('deactivated'); },
    beforeUnmount() { calls.push('beforeUnmount'); },
    unmounted() { calls.push('unmounted'); },
  }, { template: '<p>{{ count }}</p>' });
  const target = host();
  component.mount(target);
  component.state.count = 1;
  component.update();
  component.unmount();
  assert.deepEqual(calls, [
    'beforeCreate', 'created', 'beforeMount', 'mounted', 'activated',
    'beforeUpdate', 'updated', 'deactivated', 'beforeUnmount', 'unmounted',
  ]);
});

test('watchers: nested paths and rejected promises are isolated', async () => {
  const watched = [];
  const component = create({
    data: () => ({ user: { name: 'Ada' }, boom: 0 }),
    watch: {
      'user.name'(next, previous) { watched.push([next, previous]); },
      boom() { return Promise.reject(new Error('watch failed')); },
    },
  }, { template: '<p>{{ user.name }}</p>' });
  const errors = [];
  const stop = onTeloceError(error => errors.push(error));
  const target = host();
  component.mount(target);
  component.state.user.name = 'Grace';
  component.state.boom = 1;
  component.update();
  await settle();
  assert.deepEqual(watched, [['Grace', 'Ada']]);
  assert.ok(errors.some(error => error.phase === 'watch:boom'));
  stop();
  component.unmount();
});

test('SSR hydration: matching markup is preserved and mismatch is reported', () => {
  const errors = [];
  const stop = onTeloceError(error => errors.push(error));
  const target = host();
  target.setAttribute('data-teloce-ssr', '1');
  target.innerHTML = '<p>0</p>';
  const paragraph = target.firstElementChild;
  const component = create({ data: () => ({ count: 0 }) }, { template: '<p>{{ count }}</p>' });
  component.mount(target);
  assert.equal(target.firstElementChild, paragraph);
  assert.equal(target.hasAttribute('data-teloce-ssr'), false);
  component.state.count = 1;
  component.update();
  assert.equal(target.textContent, '1');
  component.unmount();

  const bad = host();
  bad.setAttribute('data-teloce-ssr', '1');
  bad.innerHTML = '<div>wrong</div>';
  const other = create({ data: () => ({ count: 0 }) }, { template: '<p>{{ count }}</p>' });
  other.mount(bad);
  assert.ok(errors.some(error => error.category === 'hydration'));
  other.unmount();
  stop();
});

test('signals and props: signal props stay subscribed and attrs are normalized', () => {
  const component = create({ props: { title: String } }, {
    template: '<p data-teloce-bind-text="title"></p>',
    props: { title: 'first', $attrs: { title: 'ignored' } },
  });
  const target = host();
  component.mount(target);
  assert.equal(target.textContent, 'first');
  component.updateProps({ title: 'second', $attrs: { role: 'note' } });
  assert.equal(target.textContent, 'second');
  assert.deepEqual(component.state.$attrs, { role: 'note' });
  component.unmount();
});

test('children: mount and hydrate child instances', () => {
  const events = [];
  const child = {
    mount(element, props) {
      events.push(['mount', props.title]);
      return { unmount() { events.push(['child-unmount']); } };
    },
    hydrate(element, props) {
      events.push(['hydrate', props.title]);
      return { unmount() { events.push(['child-unmount']); } };
    },
  };
  const component = create({}, {
    template: '<child-widget title="hello"></child-widget>'
      + '<child-widget data-teloce-ssr-boundary title="later"></child-widget>',
    components: { 'child-widget': child },
  });
  const target = host();
  component.mount(target);
  assert.deepEqual(events.slice(0, 2), [['mount', 'hello'], ['hydrate', 'later']]);
  component.unmount();
  assert.equal(events.filter(event => event[0] === 'child-unmount').length, 2);
});

test('direct bindings: text nodes and targeted regions update without a full rebuild', async () => {
  const component = create({ data: () => ({ count: 0 }) }, {
    template: '<p><!--teloce-text:t0-->{{ count }}</p><!--teloce-region:r0--><for item="item" in="items"><span>{{ item }}</span></for><!--teloce-region-end:r0-->',
    direct: true,
    directPlan: {
      enabled: true,
      bindings: [{ id: 't0', kind: 'text', name: '', expression: 'count', dependencies: ['count'] }],
      regions: [{ id: 'r0', template: '<for item="item" in="items"><span>{{ item }}</span></for>', dependencies: ['items'] }],
    },
  });
  component.state.items = ['a'];
  const target = host();
  component.mount(target);
  const textNode = target.querySelector('p').lastChild;
  component.state.count = 3;
  component.state.items = ['a', 'b'];
  component.update();
  await settle();
  assert.equal(target.textContent.includes('3'), true);
  assert.equal(target.querySelector('p').lastChild, textNode);
  assert.equal(target.querySelectorAll('span').length, 2);
  component.unmount();
});

test('lazy: retries rejected imports and stale handles cannot destroy a new mount', async () => {
  let loads = 0;
  let destroys = 0;
  const lazy = __teloceLazy(async () => {
    loads += 1;
    if (loads === 1) throw new Error('offline');
    return {
      mount(target) {
        target.textContent = 'ready';
        return { unmount() { destroys += 1; target.replaceChildren(); } };
      },
    };
  });
  const first = host();
  const second = host();
  const failed = lazy.mount(first);
  await settle();
  assert.equal(first.textContent, '');
  const stale = lazy.mount(first);
  await settle();
  assert.equal(first.textContent, 'ready');
  const current = lazy.mount(second);
  await settle();
  assert.equal(loads, 2);
  stale.unmount();
  assert.equal(first.textContent, '');
  assert.equal(second.textContent, 'ready');
  current.unmount();
  assert.equal(destroys, 2);
  failed.unmount();
});

test('query state: descriptors hydrate from the URL and write back on update', () => {
  const original = window.location.href;
  window.history.replaceState({}, '', '/?page=2&tag=%5B%22a%22%2C%22b%22%5D');
  const component = create({
    queryState: { page: { key: 'page', type: 'number' }, tags: { key: 'tag', type: 'array' } },
  }, { template: '<p>{{ page }}</p>' });
  const target = host();
  component.mount(target);
  assert.equal(component.state.page, 2);
  assert.deepEqual(component.state.tags, ['a', 'b']);
  component.state.page = 3;
  component.update();
  assert.equal(new URL(window.location.href).searchParams.get('page'), '3');
  component.unmount();
  window.history.replaceState({}, '', original);
});

test('built-in transitions animate enter nodes with parsed options', () => {
  const animations = [];
  globalThis.Element.prototype.animate = function animate(frames, options) {
    animations.push({ frames, options });
    return { finished: Promise.resolve() };
  };
  const component = create({}, {
    template: '<p data-teloce-transition="fade: { duration: 8 }">a</p>'
      + '<span data-teloce-transition="slide: { axis: \'x\', distance: 4 }">b</span>'
      + '<em data-teloce-transition="scale">c</em>',
  });
  const target = host();
  component.mount(target);
  assert.equal(animations.length, 3);
  assert.deepEqual(animations[0].options, { duration: 8, easing: 'ease', fill: 'forwards' });
  assert.match(animations[1].frames[0].transform, /translateX\(4px\)/);
  assert.match(animations[2].frames[0].transform, /scale\(0\.9\)/);
  component.unmount();
  delete globalThis.Element.prototype.animate;
});

test('filters with comma-separated arguments use the shared argument splitter', () => {
  const component = create({ data: () => ({ text: 'abcdef' }) }, {
    template: '<p data-teloce-bind-text="text | slice: \'a\', 3"></p>',
    filters: { slice: (value, start, end) => String(value).slice(Number(start), Number(end)) },
  });
  const target = host();
  component.mount(target);
  assert.equal(target.querySelector('p').textContent, 'abc');
  component.unmount();
});

test('virtual lists render bounded rows with zero overscan', () => {
  const body = encodeURIComponent('<p>{{ item.label }}</p>');
  const component = create({
    data: () => ({ items: Array.from({ length: 20 }, (_, id) => ({ id, label: String(id) })) }),
  }, {
    template: `<div data-teloce-virtual-for data-teloce-virtual-collection="items" data-teloce-virtual-item="item" data-teloce-virtual-key="item.id" data-teloce-virtual-item-height="40" data-teloce-virtual-overscan="0" data-teloce-virtual-body="${body}"><div class="teloce-virtual-spacer"></div><div class="teloce-virtual-content"></div></div>`,
  });
  const target = host();
  component.mount(target);
  assert.equal(target.querySelectorAll('.teloce-virtual-content p').length, 8);
  component.unmount();
  assert.equal(target.children.length, 0);
});

test('live adapters apply payloads and ignore callbacks after unmount', () => {
  let apply;
  let destroyed = 0;
  globalThis.__teloceLiveAdapters = {
    demo(callback) {
      apply = callback;
      return () => { destroyed += 1; };
    },
  };
  const component = create({ data: () => ({ result: null }) }, {
    template: '<div live="demo" live-target="result"></div>',
  });
  const target = host();
  component.mount(target);
  apply({ value: 7 });
  assert.deepEqual(component.state.result, { value: 7 });
  component.unmount();
  apply({ value: 'stale' });
  assert.deepEqual(component.state.result, { value: 7 });
  assert.equal(destroyed, 1);
});

test('data-table directive delegates configuration and unmounts its instance', async () => {
  const seen = [];
  const factory = (element, config) => {
    seen.push(['create', config.rows.length]);
    return {
      update(next) { seen.push(['update', next.rows.length]); },
      unmount() { seen.push(['unmount']); },
    };
  };
  const component = create({ data: () => ({ table: { rows: [1, 2] } }) }, {
    template: '<div data-teloce-data-table="table"></div>',
    table: factory,
  });
  const target = host();
  component.mount(target);
  assert.deepEqual(seen, [['create', 2]]);
  component.state.table = { rows: [1, 2, 3] };
  component.update();
  await settle();
  assert.deepEqual(seen.at(-1), ['update', 3]);
  component.unmount();
  assert.deepEqual(seen.at(-1), ['unmount']);
});
