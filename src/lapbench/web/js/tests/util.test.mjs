import { test } from 'node:test';
import assert from 'node:assert/strict';
import { bsearchNearest, fmtLapTime, fmtDelta, fmtSessionHeader } from '../util.js';

test('fmtLapTime', () => {
  assert.equal(fmtLapTime(112220), '1:52.220');
  assert.equal(fmtLapTime(59004), '0:59.004');
});
test('fmtDelta uses a true minus sign and explicit plus', () => {
  assert.equal(fmtDelta(-0.316), '\u22120.316');
  assert.equal(fmtDelta(1.13), '+1.130');
  assert.equal(fmtDelta(0), '+0.000');
});
test('bsearchNearest', () => {
  assert.equal(bsearchNearest([0, 10, 20], 14), 1);
  assert.equal(bsearchNearest([0, 10, 20], 16), 2);
  assert.equal(bsearchNearest([0, 10, 20], -5), 0);
  assert.equal(bsearchNearest([0, 10, 20], 99), 2);
});
test('fmtSessionHeader', () =>
  assert.equal(fmtSessionHeader('2026-10-20T14:32:05'), '20 Oct \u00b7 14:32'));
