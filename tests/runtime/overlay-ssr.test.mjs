// Without a DOM (server-side rendering, a worker) the overlay must be inert rather than throw.
import assert from 'node:assert/strict';
import test from 'node:test';

const { installErrorOverlay } = await import('../../src/teloce/runtime/overlay.js');

test('returns an inert controller when there is no document', () => {
  assert.equal(typeof document, 'undefined');
  const overlay = installErrorOverlay();
  assert.doesNotThrow(() => {
    overlay.setBuildErrors([{ message: 'x' }]);
    overlay.report({ message: 'x' });
    overlay.open();
    overlay.dismiss();
    overlay.clear();
    overlay.destroy();
  });
  assert.equal(overlay.count, 0);
});
