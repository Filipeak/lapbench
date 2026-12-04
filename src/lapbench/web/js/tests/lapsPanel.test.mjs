import { test } from 'node:test';
import assert from 'node:assert/strict';

import { defaultTicks, pickReference } from '../lapsPanel.js';

// Laps newest first, across two sessions. The fastest lap overall (old-3) is invalid.
const laps = [
  { id: 'new-2', session_id: 'new', lap_time_ms: 61000, valid: true, tags: ['session best'] },
  { id: 'new-3', session_id: 'new', lap_time_ms: 62000, valid: true, tags: [] },
  { id: 'old-2', session_id: 'old', lap_time_ms: 60000, valid: true, tags: ['best'] },
  { id: 'old-3', session_id: 'old', lap_time_ms: 59000, valid: false, tags: ['track limits'] },
];

test('default ticks: personal best plus newest session best', () => {
  assert.deepEqual(defaultTicks(laps), ['old-2', 'new-2']);
});

test('default ticks: just the best when it is in the newest session', () => {
  const bestInNewest = { ...laps[2], session_id: 'new' };

  assert.deepEqual(defaultTicks([bestInNewest]), ['old-2']);
});

test('default ticks: nothing valid falls back to the newest lap', () => {
  const invalidOnly = [laps[3]];

  assert.deepEqual(defaultTicks(invalidOnly), ['old-3']);
});

test('reference: explicit choice wins if ticked, else fastest valid ticked lap', () => {
  // no explicit choice: the fastest valid ticked lap
  assert.equal(pickReference(laps, ['new-2', 'new-3'], null), 'new-2');
  assert.equal(pickReference(laps, ['new-2', 'old-3'], null), 'new-2');

  // an explicit choice wins only while it is ticked
  assert.equal(pickReference(laps, ['new-2', 'new-3'], 'new-3'), 'new-3');
  assert.equal(pickReference(laps, ['new-2'], 'old-2'), 'new-2');

  // nothing ticked, no reference
  assert.equal(pickReference(laps, [], null), null);
});
