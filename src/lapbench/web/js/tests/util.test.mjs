import { test } from 'node:test';
import assert from 'node:assert/strict';

import { bsearchNearest, fmtLapTime, fmtDelta, fmtSessionHeader } from '../util.js';

test('fmtLapTime', () => {
  assert.equal(fmtLapTime(112220), '1:52.220');
  assert.equal(fmtLapTime(59004), '0:59.004');
});

test('fmtDelta uses a true minus sign and explicit plus', () => {
  // − is the minus sign, not a hyphen
  assert.equal(fmtDelta(-0.316), '−0.316');
  assert.equal(fmtDelta(1.13), '+1.130');
  assert.equal(fmtDelta(0), '+0.000');
});

test('bsearchNearest', () => {
  const xs = [0, 10, 20];

  assert.equal(bsearchNearest(xs, 14), 1);
  assert.equal(bsearchNearest(xs, 16), 2);
  assert.equal(bsearchNearest(xs, -5), 0);
  assert.equal(bsearchNearest(xs, 99), 2);
});

test('fmtSessionHeader', () => {
  // · is the middle dot
  assert.equal(fmtSessionHeader('2026-10-20T14:32:05'), '20 Oct · 14:32');
});
