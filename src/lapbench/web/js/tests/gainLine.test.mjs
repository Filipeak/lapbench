import { test } from 'node:test';
import assert from 'node:assert/strict';
import { GAIN_COLORS, gainLevels, gainRate, rateScale } from '../gainLine.js';

const dist = Array.from({ length: 401 }, (_, i) => i * 5); // 0..2000 m every 5 m
// losing 0.2 s between 500 and 700 m, gaining 0.1 s between 1200 and 1300 m, level elsewhere
const delta = dist.map(d =>
  d < 500
    ? 0
    : d < 700
      ? (d - 500) / 1000
      : d < 1200
        ? 0.2
        : d < 1300
          ? 0.2 - (d - 1200) / 1000
          : 0.1,
);

test('gain rate: + where the delta grows (losing), − where it shrinks, 0 where level', () => {
  const r = gainRate(dist, delta, 30);
  const at = d => r[dist.indexOf(d)];
  assert.ok(Math.abs(at(600) - 0.001) < 1e-9);
  assert.ok(Math.abs(at(1250) + 0.001) < 1e-9);
  assert.equal(at(1000), 0);
  assert.equal(at(1800), 0);
});

test('gain rate survives missing delta values', () => {
  const holes = delta.map((v, i) => (i % 7 === 3 ? null : v));
  assert.ok(gainRate(dist, holes, 30).every(Number.isFinite));
});

test('levels: −3 (gaining fast) .. +3 (losing fast), 0 when level', () => {
  const r = gainRate(dist, delta, 30);
  const lv = gainLevels(r, rateScale(r));
  assert.equal(lv[dist.indexOf(600)], 3);
  assert.equal(lv[dist.indexOf(1250)], -3);
  assert.equal(lv[dist.indexOf(1000)], 0);
  assert.equal(GAIN_COLORS.length, 7);
});

test('scale has a floor, so near-identical laps are not painted bright', () => {
  assert.ok(rateScale(dist.map(() => 1e-7)) >= 2e-4);
});
