// Security tests for the teloce/secure browser helpers.
import test from 'node:test';
import assert from 'node:assert/strict';
import { installDom } from './helpers.mjs';

const { window } = installDom();
Object.defineProperty(globalThis, 'location', { value: window.location, configurable: true, writable: true });

const {
  escapeHtml,
  escapeAttribute,
  safeUrl,
  safeRedirect,
  trusted,
  isTrustedHtml,
  sanitize,
  safeGet,
  safeSet,
  postMessage,
  onMessage,
  tokenStore,
} = await import('../../src/teloce/runtime/secure.js');

test('escape helpers escape HTML and attribute contexts', () => {
  assert.equal(escapeHtml('<a href="x">&\'`'), '&lt;a href=&quot;x&quot;&gt;&amp;&#39;&#96;');
  assert.equal(escapeAttribute('" onmouseover="x'), '&quot; onmouseover=&quot;x');
});

test('safeUrl allows safe schemes and relative URLs', () => {
  assert.equal(safeUrl('https://example.com/path?q=1#x'), 'https://example.com/path?q=1#x');
  assert.equal(safeUrl('/dashboard?tab=1'), '/dashboard?tab=1');
  assert.equal(safeUrl('mailto:user@example.com'), 'mailto:user@example.com');
  assert.equal(safeUrl('tel:+123'), 'tel:+123');
  assert.equal(safeUrl('relative/page.html'), 'relative/page.html');
});

test('safeUrl rejects script, data, control-character and encoded schemes', () => {
  for (const value of [
    'javascript:alert(1)',
    'JaVaScRiPt:alert(1)',
    ' javascript:alert(1)',
    'java\tscript:alert(1)',
    'java\nscript:alert(1)',
    'java\u0000script:alert(1)',
    '&#106;avascript:alert(1)',
    '&#x6a;avascript:alert(1)',
    '&colon;javascript',
    '&amp;#106;avascript:alert(1)',
    'vbscript:msgbox(1)',
    'data:text/html,<script>alert(1)</script>',
    'file:///etc/passwd',
    '//evil.example/x',
    '/\\evil.example/x',
    '\\\\evil.example\\x',
    'https://example.com\\@evil.example/',
  ]) {
    assert.equal(safeUrl(value), '', `expected rejection for ${JSON.stringify(value)}`);
  }
});

test('safeUrl options allow explicit origins and data images', () => {
  assert.equal(safeUrl('https://cdn.example.com/a.js', { allowedOrigins: ['https://cdn.example.com'] }), 'https://cdn.example.com/a.js');
  assert.equal(safeUrl('https://evil.example/a.js', { allowedOrigins: ['https://cdn.example.com'] }), '');
  assert.equal(safeUrl('data:image/png;base64,iVBORw0KGgo=', { allowDataImages: true }), 'data:image/png;base64,iVBORw0KGgo=');
  assert.equal(safeUrl('data:image/svg+xml;base64,PHN2Zz4=', { allowDataImages: true }), '');
  assert.equal(safeUrl('https://cdn.example.com/x', { allowedProtocols: ['https'] }), 'https://cdn.example.com/x');
  assert.equal(safeUrl('http://cdn.example.com/x', { allowedProtocols: ['https'] }), '');
  assert.equal(safeUrl('/x', { allowRelative: false }), '');
  assert.equal(safeUrl('//cdn.example.com/x', { allowProtocolRelative: true, base: 'https://app.test/' }), '//cdn.example.com/x');
  assert.equal(safeUrl('//evil.example/x', { allowProtocolRelative: true, allowedOrigins: ['https://cdn.example.com'], base: 'https://app.test/' }), '');
});

test('safeRedirect keeps same-origin paths and rejects open redirects', () => {
  assert.equal(safeRedirect('/account?tab=1'), '/account?tab=1');
  assert.equal(safeRedirect('account/settings'), 'account/settings');
  assert.equal(safeRedirect('https://evil.example/phish'), '/');
  assert.equal(safeRedirect('//evil.example/phish'), '/');
  assert.equal(safeRedirect('javascript:alert(1)'), '/');
  assert.equal(safeRedirect('https://app.test/inside'), '/inside');
  assert.equal(safeRedirect('https://partner.test/ok', { allowedOrigins: ['https://partner.test'] }), 'https://partner.test/ok');
  assert.equal(safeRedirect('https://evil.example/x', { fallback: '/login' }), '/login');
  assert.equal(safeRedirect('https://app.test/x', { base: 'https://app.test/' }), '/x');
});

test('sanitize strips scripts, styles, forms, frames and event handlers', () => {
  const payload = [
    '<script>alert(1)</script>',
    '<style>body{background:url(https://evil.example/x)}</style>',
    '<iframe src="https://evil.example"></iframe>',
    '<form action="https://evil.example"><input name="password"></form>',
    '<img src="x" onerror="alert(1)">',
    '<b onclick="alert(1)">bold</b>',
    '<a href="javascript:alert(1)">link</a>',
    '<div style="background:url(javascript:alert(1))">styled</div>',
  ].join('');
  const clean = sanitize(payload);
  assert.equal(clean.includes('<script'), false);
  assert.equal(clean.includes('<style'), false);
  assert.equal(clean.includes('<iframe'), false);
  assert.equal(clean.includes('<form'), false);
  assert.equal(clean.includes('<input'), false);
  assert.equal(clean.includes('onerror'), false);
  assert.equal(clean.includes('onclick'), false);
  assert.equal(clean.includes('javascript:'), false);
  assert.equal(clean.includes('style='), false);
  assert.match(clean, /<b>bold<\/b>/);
  assert.match(clean, /<a>link<\/a>/);
  assert.match(clean, /<img src="x">/);
});

test('sanitize blocks encoded URL schemes and SVG active content', () => {
  const payload = [
    '<a href="java&#x09;script:alert(1)">a</a>',
    '<a href="&#106;avascript:alert(1)">b</a>',
    '<a href="//evil.example/x">c</a>',
    '<img srcset="https://ok.example/a.png 1x, javascript:alert(1) 2x">',
    '<svg><a xlink:href="javascript:alert(1)"><text>x</text></a></svg>',
    '<svg><foreignObject><iframe src="https://evil.example"></iframe></foreignObject></svg>',
    '<svg><animate attributeName="href" values="javascript:alert(1)"></animate></svg>',
    '<svg><use href="https://evil.example/x.svg#y"></use></svg>',
    '<math><mtext><script>alert(1)</script></mtext></math>',
  ].join('');
  const clean = sanitize(payload);
  assert.equal(clean.includes('javascript:'), false);
  assert.equal(clean.includes('//evil.example'), false);
  assert.equal(clean.includes('<foreignObject'), false);
  assert.equal(clean.includes('<animate'), false);
  assert.equal(clean.includes('<use'), false);
  assert.equal(clean.includes('<math'), false);
  assert.equal(clean.includes('srcset'), false);
  assert.equal(clean.includes('xlink:href'), false);
  assert.match(clean, /<svg><a><text>x<\/text><\/a><\/svg>/);
});

test('sanitize adds rel noopener noreferrer to _blank links', () => {
  const clean = sanitize('<a href="https://example.com" target="_blank" rel="noopener">x</a>');
  assert.match(clean, /rel="noopener noreferrer"/);
  assert.equal(sanitize('<a href="https://example.com" target="evil">x</a>').includes('target='), false);
});

test('sanitize allows data images only when explicitly enabled', () => {
  const payload = '<img src="data:image/png;base64,iVBORw0KGgo=" alt="ok">';
  assert.equal(sanitize(payload).includes('data:image'), false);
  assert.equal(sanitize(payload, { allowDataImages: true }).includes('data:image'), true);
  const svgData = '<img src="data:image/svg+xml;base64,PHN2Zz4=">';
  assert.equal(sanitize(svgData, { allowDataImages: true }).includes('data:image'), false);
});

test('sanitize supports a style allowlist for reviewed CSS', () => {
  const payload = '<p style="color: red">ok</p><p style="background:url(javascript:x)">bad</p>';
  const clean = sanitize(payload, { allowStyle: true });
  assert.match(clean, /<p style="color: red">ok<\/p>/);
  assert.equal(clean.includes('javascript:'), false);
});

test('trusted marks reviewed HTML and isTrustedHtml verifies the marker', () => {
  assert.equal(isTrustedHtml('<b>x</b>'), false);
  assert.throws(() => trusted('<b>x</b>', ''), TypeError);
  assert.throws(() => trusted('<b>x</b>'), TypeError);
  const value = trusted('<b>reviewed</b>', 'generated from a trusted template');
  assert.equal(isTrustedHtml(value), true);
  assert.equal(String(value), '<b>reviewed</b>');
  assert.equal(Object.keys(value).includes('reason'), false);
  assert.equal(Object.getOwnPropertyDescriptor(value, 'reason').enumerable, false);
});

test('safeGet and safeSet avoid prototype traversal and pollution', () => {
  const data = { profile: { name: 'Ada' } };
  assert.equal(safeGet(data, 'profile.name'), 'Ada');
  assert.equal(safeGet(data, 'profile.missing', 'fallback'), 'fallback');
  assert.equal(safeGet(data, '__proto__.polluted'), undefined);
  assert.equal(safeGet(data, 'constructor.prototype'), undefined);
  assert.equal(safeGet(data, 'toString'), undefined);
  assert.equal(safeSet(data, 'profile.role', 'admin'), true);
  assert.equal(data.profile.role, 'admin');
  assert.equal(safeSet(data, '__proto__.polluted', true), false);
  assert.equal(safeSet(data, 'constructor.prototype.polluted', true), false);
  assert.equal(({}).polluted, undefined);
  assert.equal(safeSet(null, 'a', 1), false);
});

test('postMessage requires an explicit target origin and onMessage filters origins', () => {
  const sent = [];
  const target = { postMessage: (...args) => sent.push(args) };
  assert.throws(() => postMessage(target, { ok: true }, { targetOrigin: '*' }), TypeError);
  assert.throws(() => postMessage(target, { ok: true }, {}), TypeError);
  postMessage(target, { ok: true }, { targetOrigin: 'https://app.test' });
  assert.deepEqual(sent, [[{ ok: true }, 'https://app.test']]);

  const received = [];
  const listeners = new Set();
  const messages = {
    addEventListener: (type, listener) => { if (type === 'message') listeners.add(listener); },
    removeEventListener: (type, listener) => { if (type === 'message') listeners.delete(listener); },
  };
  const dispatch = (origin, data) => {
    for (const listener of [...listeners]) listener({ origin, data, source: messages });
  };
  assert.throws(() => onMessage(messages, () => {}, {}), TypeError);
  const off = onMessage(messages, event => received.push(event.data), { allowedOrigins: ['https://app.test'] });
  dispatch('https://evil.test', 'bad');
  dispatch('https://app.test', 'good');
  assert.deepEqual(received, ['good']);
  off();
  dispatch('https://app.test', 'after');
  assert.deepEqual(received, ['good']);
});

test('tokenStore keeps tokens in memory only and validates input', () => {
  tokenStore.clear();
  assert.equal(tokenStore.set('session', 'abc'), true);
  assert.equal(tokenStore.get('session'), 'abc');
  assert.equal(tokenStore.has('session'), true);
  assert.equal(tokenStore.size, 1);
  assert.throws(() => tokenStore.set('', 'x'), TypeError);
  assert.throws(() => tokenStore.set('session', ''), TypeError);
  tokenStore.remove('session');
  assert.equal(tokenStore.get('session'), null);
  assert.equal(tokenStore.size, 0);
});
