import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fmtG, ggExtent, ggXY, hasG, rangeIndices } from '../ggCircle.js';

const lap = (lat, lon, xs = lat.map((_, i) => i * 10)) => ({ xs, ch: { g_lat: lat, g_lon: lon } });

test('hasG: both G channels needed', () => {
  assert.ok(hasG(lap([0], [0])));
  assert.ok(!hasG({ ch: { g_lat: [0] } }));
});
test('ggExtent: rings out to the next whole g of the largest G, at least 1', () => {
  assert.equal(ggExtent([lap([0.2, -0.4], [0.1, 0.3])]), 1);
  assert.equal(ggExtent([lap([2.6, -1], [0, 0]), lap([0, 0], [-3.95, 1.2])]), 4);
});
test('ggExtent: a lone kerb spike does not shrink the circle', () => {
  const lat = Array.from({ length: 1000 }, (_, i) => Math.sin(i / 20) * 2.5);
  lat[500] = 9;
  assert.equal(
    ggExtent([
      lap(
        lat,
        lat.map(() => 0),
      ),
    ]),
    3,
  );
});
test('rangeIndices: first and last sample inside the zoomed range, null when none', () => {
  const xs = [0, 10, 20, 30, 40];
  assert.deepEqual(rangeIndices(xs, null), [0, 4]);
  assert.deepEqual(rangeIndices(xs, [15, 35]), [2, 3]);
  assert.equal(rangeIndices(xs, [41, 50]), null);
});
test('ggXY: right-hand corner plots right of centre, braking below it', () => {
  const [x, y] = ggXY(1, -2, 100, 2); // centre (100, 100), radius 100 px for 2 g
  assert.deepEqual([x, y], [150, 200]);
});
test('fmtG: signed with two decimals', () => {
  assert.equal(fmtG(2.614), '+2.61');
  assert.equal(fmtG(-3.95), '−3.95');
  assert.equal(fmtG(null), '—');
});
