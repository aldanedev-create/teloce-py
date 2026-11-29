/** Compile-only PPR boundary contract fixtures. */
import {
  __teloceBoundary, __teloceApplyPayload, __teloceHydrateBoundary,
  __teloceFlushBoundaries, __teloceAdoptBoundaries, registerBoundary, startBoundaries,
} from '../../src/teloce/runtime/boundaries.js';

const root = document.createElement('div');
const boundary = document.createElement('div');
const payload = document.createElement('template');

const found = __teloceBoundary('one');
if (found) {
  const changed = __teloceApplyPayload(found, payload);
  changed.valueOf();
  __teloceFlushBoundaries(found);
  __teloceAdoptBoundaries(found);
}
__teloceHydrateBoundary('one').valueOf();
registerBoundary('one', (props, element) => {
  Object.keys(props);
  element.setAttribute('data-hydrated', '1');
});
startBoundaries();

// @ts-expect-error Boundary ids are strings.
__teloceBoundary(42);
// @ts-expect-error Hydrators receive a props record.
registerBoundary('two', (props) => props.toFixed());
// @ts-expect-error Payload must be an element.
__teloceApplyPayload(root, 'template');
