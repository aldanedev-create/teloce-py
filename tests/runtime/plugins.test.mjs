// Unit tests for the small runtime plugins (forms, i18n, head, accessibility).
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { installDom, freshBody } from './helpers.mjs';

installDom();
globalThis.location = new URL('https://app.test/path');
const { createForm, required, minLength, email } = await import('../../src/teloce/runtime/plugins/forms.js');
const { createI18n } = await import('../../src/teloce/runtime/plugins/i18n.js');
const { createHead } = await import('../../src/teloce/runtime/plugins/head.js');
const { createAccessibility } = await import('../../src/teloce/runtime/plugins/accessibility.js');

beforeEach(() => {
  freshBody();
  document.head.innerHTML = '';
  document.title = 'Original';
});

test('forms: validation, touched state, server errors, reset and duplicate submit guards', async () => {
  const form = createForm({ name: '', email: '' }, {
    name: [required, minLength(3)],
    email: [email],
  });
  const seen = [];
  const stop = form.subscribe(() => seen.push(1));
  assert.equal(required('  '), 'This field is required');
  assert.equal(minLength(3)('ab'), 'Use at least 3 characters');
  assert.equal(email('bad'), 'Enter a valid email');
  assert.equal(await form.submit(() => { throw new Error('should not run'); }), undefined);
  assert.equal(form.status.errors.name, 'This field is required');
  form.set('name', 'Ada');
  form.set('email', 'ada@example.test');
  form.touch('name');
  assert.equal(form.status.touched.name, true);
  assert.equal(form.validate(), true);
  let submitted = 0;
  await form.submit(async values => { submitted += 1; await Promise.resolve(); return values.name; });
  assert.equal(submitted, 1);
  form.setServerErrors([{ loc: ['body', 'email'], msg: 'taken' }]);
  assert.equal(form.status.errors.email, 'taken');
  form.setServerErrors([{ loc: ['body', 'unknown'], message: 'global' }]);
  assert.equal(form.status.errors._form, 'global');
  form.setServerErrors({ name: 'duplicate' });
  assert.equal(form.status.errors.name, 'duplicate');
  form.reset();
  assert.deepEqual(form.values, { name: '', email: '' });
  assert.throws(() => form.set('missing', 1), /Unknown form field/);
  stop();
  const count = seen.length;
  form.set('name', 'x');
  assert.equal(seen.length, count);
});

test('forms: blocks reset during submission', async () => {
  const form = createForm({ value: 'a' });
  const pending = form.submit(async () => {
    assert.throws(() => form.reset(), /Cannot reset a submitting form/);
    await Promise.resolve();
  });
  await pending;
  assert.equal(form.status.submitting, false);
});

test('i18n: locale switching, plural forms, formatting and subscriptions', () => {
  const i18n = createI18n({
    locale: 'en',
    messages: {
      en: { hello: 'Hello {name}', items: { one: 'One item', other: '{count} items' } },
      fr: { hello: 'Bonjour {name}' },
    },
  });
  const seen = [];
  const stop = i18n.subscribe(() => seen.push(i18n.locale));
  assert.equal(i18n.t('hello', { name: 'Ada' }), 'Hello Ada');
  assert.equal(i18n.t('items', { count: 1 }), 'One item');
  assert.equal(i18n.t('items', { count: 3 }), '3 items');
  assert.equal(i18n.t('missing'), 'missing');
  assert.equal(i18n.t('hello', {}), 'Hello {name}');
  i18n.setLocale('fr');
  assert.equal(i18n.t('hello', { name: 'Ada' }), 'Bonjour Ada');
  assert.equal(i18n.t('items', { count: 2 }), '2 items');
  assert.equal(typeof i18n.number(1234.5), 'string');
  assert.equal(typeof i18n.date(new Date('2026-01-01')), 'string');
  assert.deepEqual(seen, ['fr']);
  stop();
  i18n.setLocale('en');
  assert.equal(seen.length, 1);
});

test('head: owns only its tags, validates URLs and restores the title', () => {
  const foreign = document.createElement('meta');
  foreign.setAttribute('name', 'description');
  foreign.setAttribute('content', 'keep');
  document.head.append(foreign);
  const head = createHead({ title: 'Default' });
  assert.equal(document.title, 'Default');
  head.set({ description: 'Page', canonical: '/page', ogTitle: 'Social', ogImage: 'https://app.test/img.png' });
  assert.equal(document.querySelectorAll('[data-teloce-head]').length, 4);
  assert.equal(foreign.isConnected, true);
  assert.equal(document.querySelector('link[rel="canonical"]').getAttribute('href'), 'https://app.test/page');
  head.set({ title: 'Next' });
  assert.equal(document.title, 'Next');
  assert.equal(document.querySelectorAll('[data-teloce-head]').length, 0);
  assert.throws(() => head.set({ canonical: 'javascript:alert(1)' }), /HTTP or HTTPS/);
  head.destroy();
  assert.equal(document.title, 'Original');
});

test('accessibility: announcements, focus, dialog focus return and destroy', () => {
  const a11y = createAccessibility();
  const live = document.querySelector('[aria-live="polite"]');
  a11y.announce('Saved');
  assert.equal(live.textContent, 'Saved');
  const button = document.createElement('button');
  document.body.append(button);
  a11y.focus(button);
  assert.equal(document.activeElement, button);
  const dialog = document.createElement('dialog');
  document.body.append(dialog);
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; dialog.dispatchEvent(new window.Event('close')); };
  const close = a11y.openDialog(dialog);
  assert.equal(dialog.open, true);
  close();
  assert.equal(dialog.open, false);
  assert.equal(document.activeElement, button);
  a11y.destroy();
  assert.equal(live.isConnected, false);
});
