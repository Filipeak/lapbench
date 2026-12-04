import { test } from 'node:test';
import assert from 'node:assert/strict';

import { GAIN_COLORS, gainLevels, gainRate, rateScale } from '../gainLine.js';

// 0..2000 m, a sample every 5 m
const dist = Array.from({ length: 401 }, (_, i) => i * 5);

// The delta to the reference (s) at distance d: losing 0.2 s between 500 and 700 m,
// gaining 0.1 s back between 1200 and 1300 m, level everywhere else.
function deltaAt(d) {
  if (d < 500) return 0;
  if (d < 700) return (d - 500) / 1000;
  if (d < 1200) return 0.2;
  if (d < 1300) return 0.2 - (d - 1200) / 1000;
  return 0.1;
}

const delta = dist.map(d => deltaAt(d));

test('gain rate: + where the delta grows (losing), − where it shrinks, 0 where level', () => {
  const rate = gainRate(dist, delta, 30);
  const rateAt = d => rate[dist.indexOf(d)];

  // 0.2 s lost over 200 m is +0.001 s/m; 0.1 s gained over 100 m is −0.001 s/m
  assert.ok(Math.abs(rateAt(600) - 0.001) < 1e-9);
  assert.ok(Math.abs(rateAt(1250) + 0.001) < 1e-9);
  assert.equal(rateAt(1000), 0);
  assert.equal(rateAt(1800), 0);
});

test('gain rate survives missing delta values', () => {
  const holes = delta.map((v, i) => (i % 7 === 3 ? null : v));

  const rate = gainRate(dist, holes, 30);

  assert.ok(rate.every(Number.isFinite));
});

test('levels: −3 (gaining fast) .. +3 (losing fast), 0 when level', () => {
  const rate = gainRate(dist, delta, 30);

  const levels = gainLevels(rate, rateScale(rate));

  assert.equal(levels[dist.indexOf(600)], 3);
  assert.equal(levels[dist.indexOf(1250)], -3);
  assert.equal(levels[dist.indexOf(1000)], 0);
  assert.equal(GAIN_COLORS.length, 7);
});

test('scale has a floor, so near-identical laps are not painted bright', () => {
  const nearlyLevel = dist.map(() => 1e-7);

  assert.ok(rateScale(nearlyLevel) >= 2e-4);
});
