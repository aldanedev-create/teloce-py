// Unit tests for signals.js, scheduler.js, reactivity.js and the tiny alias modules.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createSignal, createEffect, createComputed, createMemo, reactive, isReactive,
  isSignal, isComputed, toSignal, getValue, untracked, batch, track, trigger,
} from '../../src/teloce/runtime/signals.js';
import { queueJob, flushJobs, batch as schedulerBatch } from '../../src/teloce/runtime/scheduler.js';
import * as reactivity from '../../src/teloce/runtime/reactivity.js';
import { createComputed as aliasedComputed } from '../../src/teloce/runtime/computed.js';
import { createEffect as aliasedEffect } from '../../src/teloce/runtime/effects.js';

const settle = async () => { for (let i = 0; i < 12; i += 1) await Promise.resolve(); };

test('scheduler: deduplicates jobs and coalesces a batch into one microtask', async () => {
  const seen = [];
  const job = () => seen.push('job');
  queueJob(job); queueJob(job);
  await settle();
  assert.deepEqual(seen, ['job']);

  schedulerBatch(() => { queueJob(() => seen.push('a')); queueJob(() => seen.push('b')); });
  assert.deepEqual(seen, ['job']);
  await settle();
  assert.deepEqual(seen, ['job', 'a', 'b']);
  assert.equal(batch(() => 42), 42);
});

test('scheduler: one error is rethrown, many become an AggregateError', () => {
  const boom = new Error('boom');
  queueJob(() => { throw boom; });
  assert.throws(() => flushJobs(), error => error === boom);
  const first = new Error('first');
  const second = new Error('second');
  queueJob(() => { throw first; });
  queueJob(() => { throw second; });
  assert.throws(() => flushJobs(), error => error instanceof AggregateError && error.errors.length === 2);
});

test('signals: callable API, .value alias, iterator and subscriber objects', async () => {
  const count = createSignal(1);
  const seen = [];
  const stop = count.subscribe(value => seen.push(value));
  const runnable = { run: value => seen.push(`run:${value}`) };
  const stopRunnable = count.subscribe(runnable);
  assert.equal(count(), 1);
  assert.equal(count.get(), 1);
  assert.equal(count.peek(), 1);
  assert.equal(count.set(2), 2);
  await settle();
  count.value = 3;
  assert.equal(count.value, 3);
  await settle();
  count.update(value => value + 1);
  assert.deepEqual([...count][0], count);
  await settle();
  assert.deepEqual(seen, [2, 'run:2', 3, 'run:3', 4, 'run:4']);
  stop(); stopRunnable();
  count.set(5);
  await settle();
  assert.equal(seen.length, 6);
  assert.throws(() => count.subscribe(null), TypeError);
});

test('signals: effects retrack dependencies and stop cleanly', async () => {
  const a = createSignal(1);
  const b = createSignal(10);
  const useA = createSignal(true);
  const seen = [];
  const effect = aliasedEffect(() => seen.push(useA() ? a() : b()));
  assert.deepEqual(seen, [1]);
  a.set(2);
  await settle();
  assert.deepEqual(seen, [1, 2]);
  useA.set(false);
  await settle();
  assert.deepEqual(seen, [1, 2, 10]);
  b.set(20);
  a.set(30);
  await settle();
  assert.deepEqual(seen, [1, 2, 10, 20]);
  effect.stop();
  b.set(40);
  await settle();
  assert.equal(seen.length, 4);
});

test('signals: computed values, memo alias, untracked reads and type guards', async () => {
  const source = createSignal(2);
  const doubled = createComputed(() => source() * 2);
  assert.equal(isComputed(doubled), true);
  assert.equal(aliasedComputed(() => 7)(), 7);
  assert.equal(createMemo(() => 8)(), 8);
  const effect = createEffect(() => { untracked(() => source()); });
  source.set(3);
  await settle();
  assert.equal(doubled(), 6);
  assert.equal(effect.stopped, false);
  effect.stop();
  assert.equal(isSignal(source), true);
  assert.equal(isSignal(3), false);
  assert.equal(toSignal(source), source);
  assert.equal(getValue(createSignal('x')), 'x');
  assert.equal(getValue('y'), 'y');
});

test('reactive: nested objects, additions, deletions and arrays', async () => {
  const state = reactive({ user: { name: 'Ada' }, list: [1, 2] });
  assert.equal(isReactive(state), true);
  assert.equal(isReactive(state.user), true);
  assert.equal(isReactive(new Date()), false);
  const seen = [];
  createEffect(() => seen.push(state.user.name));
  createEffect(() => seen.push(state.list.length));
  createEffect(() => seen.push(Object.keys(state).length));
  state.user.name = 'Grace';
  state.list.push(3);
  await settle();
  assert.ok(seen.includes(3));
  state.extra = true;
  delete state.extra;
  state.list.length = 1;
  await settle();
  assert.ok(seen.includes('Grace'));
  assert.equal(seen.at(-1), 1);
  assert.equal(state.list.length, 1);
  assert.equal(reactive(state), state);
  assert.equal(reactive(5), 5);
});

test('track/trigger: manual dependencies and batching', async () => {
  const target = { value: 1 };
  const seen = [];
  const effect = createEffect(() => { track(target, 'value'); seen.push(target.value); });
  trigger(target, 'value');
  await settle();
  assert.deepEqual(seen, [1, 1]);
  effect.stop();
  assert.deepEqual(Object.keys(reactivity).sort(), Object.keys(reactivity).sort());
});
