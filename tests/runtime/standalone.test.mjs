// Unit tests for the CDN-style standalone runtime.
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { installDom, freshBody } from './helpers.mjs';

installDom();
await import('../../src/teloce/runtime/standalone.js');
const teloce = globalThis.teloce;

beforeEach(() => {
  freshBody('<div id="app"></div>');
  globalThis.teloce = teloce;
});

test('standalone API: filters, helpers, components and plugin registration', () => {
  assert.equal(globalThis.teloce.version, '0.2.3');
  assert.equal(teloce.filters.uppercase('ada'), 'ADA');
  assert.equal(teloce.filters.slugify(' Hello World! '), 'hello-world');
  assert.equal(teloce.filters.truncate('abcdef', 4, '…'), 'abc…');
  assert.equal(teloce.filters.percent(0.25, 1), '25.0%');
  assert.deepEqual(teloce.filters.orderBy([{ n: 2 }, { n: 1 }], 'n'), [{ n: 1 }, { n: 2 }]);
  assert.equal(teloce.filters.json({ a: 1 }), '{"a":1}');
  assert.equal(teloce.filters.join(['a', 'b'], '-'), 'a-b');
  const installed = [];
  const plugin = {
    directives: { badge: { mounted(element, context) { element.textContent = context.value; } } },
    components: { 'my-widget': { mount(element) { element.textContent = 'widget'; } } },
    helpers: { double: value => value * 2 },
    filters: { exclaim: value => `${value}!` },
    install(api) { installed.push(api); },
    hooks: { init(api) { installed.push(api); } },
  };
  teloce.use(plugin);
  assert.equal(installed[0], teloce);
  assert.equal(teloce.helpers.double(2), 4);
  assert.equal(teloce.filters.exclaim('hi'), 'hi!');
  assert.equal(teloce.directives.badge.mounted.name, 'mounted');
  assert.equal(teloce.components['my-widget'].mount.name, 'mount');
  teloce.registerHelper('triple', value => value * 3);
  assert.equal(teloce.helpers.triple(2), 6);
  teloce.registerComponent('other', { mount() {} });
  assert.ok(teloce.components.other);
});

test('standalone createApp renders expressions, filters, loops and conditions', () => {
  const target = document.getElementById('app');
  target.innerHTML = '<p>{{ name | uppercase }}</p>'
    + '<ul><for item="item" in="items"><li>{{ item }}</li></for></ul>'
    + '<if condition="visible"><span>shown</span><else><span>hidden</span></if>'
    + '<input data-teloce-model="name">'
    + '<button data-teloce-event-click="name = \'clicked\'">go</button>';
  const app = teloce.createApp(target, { name: 'ada', items: ['a', 'b'], visible: true });
  assert.equal(target.querySelector('p').textContent, 'ADA');
  assert.deepEqual([...target.querySelectorAll('li')].map(node => node.textContent), ['a', 'b']);
  assert.equal(target.querySelector('span').textContent, 'shown');
  app.state.name = 'grace';
  assert.equal(target.querySelector('p').textContent, 'GRACE');
  const input = target.querySelector('input');
  input.value = 'typed';
  input.dispatchEvent(new window.Event('input'));
  assert.equal(app.state.name, 'typed');
  target.querySelector('button').click();
  assert.equal(app.state.name, 'clicked');
  app.unmount();
  assert.equal(target.children.length, 0);
});

test('standalone directives own cleanup and report errors without leaking', () => {
  const destroyed = [];
  teloce.directives.mark = {
    mounted(element, context) {
      element.setAttribute('data-value', String(context.value));
      return () => destroyed.push(context.value);
    },
  };
  const target = document.getElementById('app');
  target.innerHTML = '<p v-mark="count">{{ count }}</p>';
  const app = teloce.createApp(target, { count: 1 });
  assert.equal(target.querySelector('p').getAttribute('data-value'), '1');
  app.state.count = 2;
  assert.equal(target.querySelector('p').getAttribute('data-value'), '2');
  app.unmount();
  assert.equal(destroyed.length, 2);

  const errors = [];
  target.addEventListener('teloce:error', event => errors.push(event.detail));
  teloce.directives.boom = { mounted() { throw new Error('directive failed'); } };
  target.innerHTML = '<p v-boom="1"></p>';
  const bad = teloce.createApp(target, {});
  assert.deepEqual(errors.map(error => error.message), ['directive failed']);
  bad.unmount();
  delete teloce.directives.mark;
  delete teloce.directives.boom;
});

test('standalone sanitizes HTML and blocks prototype access in expressions', () => {
  const target = document.getElementById('app');
  target.innerHTML = '<div v-html="html"></div><p>{{ payload.constructor }}</p>';
  const app = teloce.createApp(target, {
    html: '<b>ok</b><script>window.pwned=1</script><a href="javascript:alert(1)">bad</a>',
    payload: {},
  });
  assert.equal(target.querySelector('script'), null);
  assert.equal(target.querySelector('a').getAttribute('href'), null);
  assert.equal(target.querySelector('p').textContent, '');
  app.unmount();
  teloce.config.allowRawHtml = true;
  target.innerHTML = '<div v-html="html"></div>';
  const raw = teloce.createApp(target, { html: '<script>window.pwned=2</script>' });
  assert.equal(target.querySelector('script') !== null, true);
  raw.unmount();
  teloce.config.allowRawHtml = false;
});
