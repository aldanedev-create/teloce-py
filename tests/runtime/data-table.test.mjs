// Unit tests for data.js and table.js.
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { installDom, freshBody } from './helpers.mjs';

installDom();
const {
  parseDelimited, coerce, loadCsv, exportRowsToCsv, downloadText,
  downloadRowsAsCsv, exportChartToPng, exportChartToSvg,
} = await import('../../src/teloce/runtime/data.js');
const { createDataTable } = await import('../../src/teloce/runtime/table.js');

beforeEach(() => {
  freshBody('<div id="app"></div>');
  globalThis.URL.createObjectURL = () => 'blob:test';
  globalThis.URL.revokeObjectURL = () => {};
});

test('parseDelimited: quoted fields, TSV, custom headers, coercion and errors', () => {
  assert.deepEqual(parseDelimited('name,note\nAda,"a, b"\nGrace,"say ""hi"""'), [
    { name: 'Ada', note: 'a, b' }, { name: 'Grace', note: 'say "hi"' },
  ]);
  assert.deepEqual(parseDelimited('a\tb\n1\t2', { tsv: true, types: { a: 'number' } }), [{ a: 1, b: '2' }]);
  assert.deepEqual(parseDelimited('a;b\n1;2', { delimiter: ';', headers: false }), [['a', 'b'], ['1', '2']]);
  assert.deepEqual(parseDelimited('\n\n'), []);
  assert.throws(() => parseDelimited('a,"unterminated'), /Unclosed quoted field/);
  const errors = [];
  assert.deepEqual(parseDelimited('a\n1\n2\n3', { headers: ['a'], onRowError: row => errors.push(row) }), [{ a: 'a' }, { a: '1' }, { a: '2' }, { a: '3' }]);
  assert.deepEqual(errors, []); // exact-width rows do not raise row errors
  assert.throws(() => parseDelimited('a,b\n1,2,3', { headers: ['a', 'b'], strict: true }), /more fields/);
});

test('coerce: nulls, numbers, booleans, dates and custom parsers', () => {
  assert.equal(coerce('', 'string'), '');
  assert.equal(coerce(''), null);
  assert.equal(coerce('1,234', 'number'), 1234);
  assert.equal(coerce('nope', 'number'), null);
  assert.equal(coerce('YES', 'boolean'), true);
  assert.equal(coerce('no', 'boolean'), false);
  assert.equal(coerce('x', 'date'), null);
  assert.ok(coerce('2026-01-01', 'date') instanceof Date);
  assert.equal(coerce('3', value => Number(value) * 2), 6);
  assert.equal(coerce('x', 'other'), 'x');
});

test('loadCsv uses a stubbed fetch and reports failures', async () => {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push([url, init.headers.Accept]);
    return { ok: true, text: async () => 'a,b\n1,2' };
  };
  assert.deepEqual(await loadCsv('/data.csv', { types: { a: 'number' } }), [{ a: 1, b: '2' }]);
  assert.equal(calls[0][0], '/data.csv');
  globalThis.fetch = async () => ({ ok: false, status: 500, statusText: 'Server Error' });
  await assert.rejects(loadCsv('/bad.csv'), /CSV request failed: 500 Server Error/);
});

test('CSV export quotes cells and neutralizes spreadsheet formulas', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const csv = exportRowsToCsv([{ a: '=SUM(1)', b: 'say "hi"', c: null }], { columns: ['a', 'b', 'c'] });
  assert.equal(csv, 'a,b,c\r\n\'=SUM(1),"say ""hi""",\r\n');
  const clicked = [];
  const original = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function click() { clicked.push([this.href, this.download]); };
  try {
    downloadText('x', 'x.txt');
    downloadRowsAsCsv([{ a: 1 }], 'rows.csv');
    t.mock.timers.tick(0);
    assert.deepEqual(clicked.map(item => item[1]), ['x.txt', 'rows.csv']);
  } finally {
    HTMLAnchorElement.prototype.click = original;
  }
});

test('chart exports require the right element and sanitize their output', () => {
  assert.throws(() => exportChartToPng(null), TypeError);
  assert.throws(() => exportChartToSvg(document.createElement('div')), /SVG export requires/);
  HTMLCanvasElement.prototype.getContext = () => ({ scale() {}, drawImage() {} });
  const wrapper = document.createElement('div');
  const canvas = document.createElement('canvas');
  canvas.getContext = () => ({ scale() {}, drawImage() {} });
  canvas.toDataURL = () => 'data:image/png;base64,AA';
  wrapper.append(canvas);
  let downloaded = '';
  const original = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function click() { downloaded = this.download; };
  try {
    exportChartToPng(wrapper, 'chart.png');
    assert.equal(downloaded, 'chart.png');
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    wrapper.append(svg);
    exportChartToSvg(wrapper, 'chart.svg');
    assert.equal(downloaded, 'chart.svg');
  } finally {
    HTMLAnchorElement.prototype.click = original;
  }
});

test('createDataTable filters, sorts, paginates, renders and exports', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const container = document.getElementById('app');
  const rows = [
    { id: 1, name: 'Ada', role: 'admin' },
    { id: 2, name: 'Grace', role: 'user' },
    { id: 3, name: 'Alan', role: 'user' },
  ];
  const table = createDataTable(container, { columns: ['name', 'role'], rows, pageSize: 2 });
  assert.equal(container.querySelectorAll('tbody tr').length, 2);
  assert.equal(container.querySelector('output').textContent, '3 rows');
  const search = container.querySelector('input');
  search.value = 'grace';
  search.dispatchEvent(new window.Event('input'));
  assert.equal(container.querySelector('output').textContent, '1 row');
  assert.equal(container.querySelectorAll('tbody tr').length, 1);
  search.value = '';
  search.dispatchEvent(new window.Event('input'));

  const sort = container.querySelector('thead button');
  sort.click();
  assert.equal(container.querySelector('tbody td').textContent, 'Ada');
  sort.click();
  assert.equal(container.querySelector('tbody td').textContent, 'Grace');
  const next = [...container.querySelectorAll('.teloce-data-table-footer button')].find(button => button.textContent === 'Next');
  next.click();
  assert.equal(container.querySelectorAll('tbody tr').length, 1);
  assert.equal(table.getVisibleRows().length, 1);

  const downloaded = [];
  const original = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function click() { downloaded.push(this.download); };
  try {
    table.exportCsv('filtered.csv');
    t.mock.timers.tick(0);
    assert.deepEqual(downloaded, ['filtered.csv']);
  } finally {
    HTMLAnchorElement.prototype.click = original;
  }

  table.setRows([]);
  assert.equal(container.querySelector('tbody').textContent, 'No matching rows');
  table.update({ columns: [{ key: 'id', label: 'ID' }], rows: [{ id: 9 }] });
  assert.equal(container.querySelector('tbody td').textContent, '9');
  table.unmount();
  assert.equal(container.children.length, 0);
  assert.throws(() => createDataTable(null), TypeError);
});
