/**
 * Executes the router modules the Python router facade emits, in hash and history mode.
 */
import assert from 'node:assert/strict';
import { join } from 'node:path';
import test from 'node:test';

import { fixtureRoot, importFile, installDom, read, settle } from './support.mjs';

installDom();

const routerDir = () => JSON.parse(read(join(fixtureRoot(), 'manifest.json'))).router;
const hashRouter = (await importFile(join(routerDir(), 'router-hash.js'))).default;

test('hash router resolves static, dynamic, optional and catch-all routes', () => {
  assert.equal(hashRouter.resolve('/').route.path, '/');
  assert.equal(hashRouter.resolve('/about').route.path, '/about');
  assert.equal(hashRouter.resolve('/users/42').route.path, '/users/:id');
  assert.deepEqual(hashRouter.resolve('/users/42').params, { id: '42' });
  assert.deepEqual(hashRouter.resolve('/users/a%20b').params, { id: 'a b' });
  assert.deepEqual(hashRouter.resolve('/blog').params, { slug: undefined });
  assert.deepEqual(hashRouter.resolve('/blog/hello').params, { slug: 'hello' });
  assert.deepEqual(hashRouter.resolve('/docs/guides/intro').params, { pathMatch: 'guides/intro' });
  assert.equal(hashRouter.resolve('/team-member').route.path, '/team-member');
  assert.equal(hashRouter.resolve('/team-member-extra'), null);
  assert.equal(hashRouter.resolve('/missing'), null);
});

test('hash router parses repeated query parameters', () => {
  assert.deepEqual(hashRouter.resolve('/about?tag=a&tag=b&page=2').query, { tag: ['a', 'b'], page: '2' });
  assert.equal(hashRouter.resolve('/about?tag=a').fullPath, '/about?tag=a');
});

test('hash router navigation updates state, signals and the URL', async () => {
  const seen = [];
  const stop = hashRouter.path.subscribe(value => seen.push(value));
  assert.equal(await hashRouter.push('/users/7'), true);
  assert.equal(hashRouter.state.path, '/users/7');
  assert.deepEqual(hashRouter.state.params, { id: '7' });
  assert.equal(hashRouter.path(), '/users/7');
  assert.ok(seen.includes('/users/7'));
  assert.match(window.location.hash, /^#\/app\/users\/7$/);

  assert.equal(await hashRouter.push({ path: '/about', query: { tag: ['a', 'b'] } }), true);
  assert.deepEqual(hashRouter.state.query, { tag: ['a', 'b'] });
  assert.match(window.location.hash, /tag=a&tag=b/);

  assert.equal(await hashRouter.push('/nope'), false);
  assert.equal(hashRouter.state.path, '/about', 'unknown routes leave state untouched');
  stop();
});

test('hash router guards can block and redirect, and unsubscribe cleanly', async () => {
  const block = hashRouter.beforeEach(() => false);
  assert.equal(await hashRouter.navigate('/docs/x'), false);
  assert.equal(hashRouter.state.path, '/about');
  block();

  const redirect = hashRouter.beforeEach(to => (to.path === '/team-member' ? '/about' : true));
  assert.equal(await hashRouter.navigate('/team-member'), true);
  assert.equal(hashRouter.state.path, '/about', 'guard redirect replaces the target');
  redirect();
});

test('hash router afterEach hooks receive the previous location', async () => {
  const transitions = [];
  const stop = hashRouter.afterEach((to, from) => transitions.push([from.path, to.path]));
  await hashRouter.navigate('/users/9');
  await hashRouter.navigate('/docs/a/b');
  stop();
  assert.deepEqual(transitions, [['/about', '/users/9'], ['/users/9', '/docs/a/b']]);
});

test('hash router mounts the matched component with route props', async () => {
  await hashRouter.navigate('/users/11');
  const container = document.createElement('div');
  document.body.append(container);
  const unmount = hashRouter.mount(container);
  assert.match(container.textContent, /"id":"11"/);

  await hashRouter.navigate('/docs/x/y');
  await settle();
  assert.match(container.textContent, /"pathMatch":"x\/y"/);

  unmount();
  assert.equal(container.textContent, '');
});

test('hash router stops navigating after destroy', async () => {
  const stop = hashRouter.beforeEach(() => true);
  stop();
  hashRouter.destroy();
  assert.equal(await hashRouter.navigate('/about'), false);
});

test('history router reads and writes real paths under its base', async () => {
  window.history.replaceState({}, '', '/app/users/7');
  const historyRouter = (await importFile(join(routerDir(), 'router-history.js'))).default;
  assert.equal(historyRouter.options.mode, 'history');
  assert.equal(historyRouter.state.path, '/users/7');
  assert.deepEqual(historyRouter.state.params, { id: '7' });

  assert.equal(await historyRouter.push('/about'), true);
  assert.equal(window.location.pathname, '/app/about');
  assert.equal(historyRouter.state.path, '/about');

  assert.equal(await historyRouter.replace('/blog/post'), true);
  assert.equal(window.location.pathname, '/app/blog/post');
  assert.deepEqual(historyRouter.state.params, { slug: 'post' });

  window.dispatchEvent(new window.PopStateEvent('popstate'));
  await settle();
  assert.equal(historyRouter.state.path, '/blog/post');
  historyRouter.destroy();
});
