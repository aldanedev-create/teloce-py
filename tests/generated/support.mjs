/**
 * Shared helpers for the generated-JavaScript suites.
 *
 * `tests/generated/test_generated_javascript.py` builds fixture projects with the real Python
 * compiler and exports their location through `TELOCE_FIXTURE_DIR`; every suite here reads only
 * those build artifacts, so a failure means the generator emitted something unusable.
 */
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

import { installDom as installDomBase } from '../runtime/helpers.mjs';

let counter = 0;

/**
 * Install jsdom plus the browser globals generated code relies on.
 *
 * Generated modules are written for a browser, so they reference bare `location` and `history`;
 * jsdom keeps those on `window`, and Node has no global equivalents.
 */
export function installDom(body) {
  const result = installDomBase(body);
  for (const name of ['location', 'history']) {
    Object.defineProperty(globalThis, name, {
      value: result.window[name],
      configurable: true,
      writable: true,
    });
  }
  // Generated code may poll or fetch on mount; default to an empty JSON response so a suite that
  // does not care about networking never touches the network.
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    headers: { get: () => 'application/json' },
    json: async () => ({}),
    text: async () => '{}',
  });
  return result;
}

/** Root directory holding every build produced for this run. */
export function fixtureRoot() {
  const dir = process.env.TELOCE_FIXTURE_DIR;
  if (!dir) throw new Error('TELOCE_FIXTURE_DIR is not set; run this suite through pytest');
  return dir;
}

/** Parsed fixture manifest describing where each build lives. */
export function manifest() {
  return JSON.parse(readFileSync(join(fixtureRoot(), 'manifest.json'), 'utf8'));
}

/** Absolute directory of the `dev`, `prod` or `memory` build. */
export function buildDir(mode) {
  const dir = manifest().builds[mode];
  if (!dir) throw new Error(`fixture manifest has no ${mode} build`);
  return dir;
}

export const read = path => readFileSync(path, 'utf8');
export const exists = path => existsSync(path);
export const write = (path, content) => writeFileSync(path, content, 'utf8');

/** Import a generated module fresh, bypassing the ESM cache between tests. */
export function importFile(path) {
  counter += 1;
  return import(`${pathToFileURL(path).href}?fixture=${counter}`);
}

/** Import generated module source after rewriting bare absolute specifiers to fixture files. */
export function importSource(source, { dir, replacements = {} }) {
  let code = source;
  for (const [specifier, target] of Object.entries(replacements)) {
    code = code.split(JSON.stringify(specifier)).join(JSON.stringify(pathToFileURL(target).href));
    code = code.split(`'${specifier}'`).join(`'${pathToFileURL(target).href}'`);
    code = code.split(`"${specifier}"`).join(`"${pathToFileURL(target).href}"`);
  }
  const file = join(dir, `__entry-${(counter += 1)}.mjs`);
  write(file, code);
  return importFile(file);
}

/** Fresh mount target attached to the document so focus/visibility APIs work. */
export function target() {
  const element = document.createElement('div');
  document.body.append(element);
  return element;
}

/** Let queued microtasks and immediate timers settle. */
export async function settle(rounds = 8) {
  for (let index = 0; index < rounds; index += 1) {
    await Promise.resolve();
  }
  await new Promise(resolve => setTimeout(resolve, 0));
}

/** Stub `fetch` with a JSON response and record every request. */
export function stubFetch(payload = { ok: true }) {
  const calls = [];
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), init });
    return {
      ok: true,
      status: 200,
      headers: { get: () => 'application/json' },
      json: async () => (typeof payload === 'function' ? payload(String(url)) : payload),
      text: async () => JSON.stringify(typeof payload === 'function' ? payload(String(url)) : payload),
    };
  };
  return calls;
}
