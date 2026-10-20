import { test } from 'node:test';
import assert from 'node:assert/strict';
import { defaultTicks, pickReference } from '../lapsPanel.js';

const laps = [
  { id: 'new-2', session_id: 'new', lap_time_ms: 61000, valid: true, tags: ['session best'] },
  { id: 'new-3', session_id: 'new', lap_time_ms: 62000, valid: true, tags: [] },
  { id: 'old-2', session_id: 'old', lap_time_ms: 60000, valid: true, tags: ['best'] },
  { id: 'old-3', session_id: 'old', lap_time_ms: 59000, valid: false, tags: ['track limits'] },
];
test('default ticks: personal best plus newest session best', () =>
  assert.deepEqual(defaultTicks(laps), ['old-2', 'new-2']));
test('default ticks: just the best when it is in the newest session', () =>
  assert.deepEqual(defaultTicks([{ ...laps[2], session_id: 'new' }]), ['old-2']));
test('default ticks: nothing valid falls back to the newest lap', () =>
  assert.deepEqual(defaultTicks([laps[3]]), ['old-3']));
test('reference: explicit choice wins if ticked, else fastest valid ticked lap', () => {
  assert.equal(pickReference(laps, ['new-2', 'new-3'], null), 'new-2');
  assert.equal(pickReference(laps, ['new-2', 'old-3'], null), 'new-2');
  assert.equal(pickReference(laps, ['new-2', 'new-3'], 'new-3'), 'new-3');
  assert.equal(pickReference(laps, ['new-2'], 'old-2'), 'new-2');
  assert.equal(pickReference(laps, [], null), null);
});
