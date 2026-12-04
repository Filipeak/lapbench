import { test } from 'node:test';
import assert from 'node:assert/strict';

import { fmtG, ggExtent, ggXY, hasG, rangeIndices } from '../ggCircle.js';

// A lap with the given lateral and longitudinal G samples, one every 10 m.
function lap(lat, lon) {
  const xs = lat.map((_, i) => i * 10);
  return { xs, ch: { g_lat: lat, g_lon: lon } };
}

test('hasG: both G channels needed', () => {
  const both = lap([0], [0]);
  const lateralOnly = { ch: { g_lat: [0] } };

  assert.ok(hasG(both));
  assert.ok(!hasG(lateralOnly));
});

test('ggExtent: rings out to the next whole g of the largest G, at least 1', () => {
  const gentle = lap([0.2, -0.4], [0.1, 0.3]);
  const hardCornering = lap([2.6, -1], [0, 0]);
  const hardBraking = lap([0, 0], [-3.95, 1.2]);

  assert.equal(ggExtent([gentle]), 1);
  assert.equal(ggExtent([hardCornering, hardBraking]), 4);
});

test('ggExtent: a lone kerb spike does not shrink the circle', () => {
  // a steady ±2.5 g weave with one 9 g kerb strike in the middle
  const lat = Array.from({ length: 1000 }, (_, i) => Math.sin(i / 20) * 2.5);
  lat[500] = 9;
  const lon = lat.map(() => 0);

  const extent = ggExtent([lap(lat, lon)]);

  assert.equal(extent, 3);
});

test('rangeIndices: first and last sample inside the zoomed range, null when none', () => {
  const xs = [0, 10, 20, 30, 40];

  assert.deepEqual(rangeIndices(xs, null), [0, 4]);
  assert.deepEqual(rangeIndices(xs, [15, 35]), [2, 3]);
  assert.equal(rangeIndices(xs, [41, 50]), null);
});

test('ggXY: right-hand corner plots right of centre, braking below it', () => {
  // centre (100, 100), radius 100 px for 2 g
  const [x, y] = ggXY(1, -2, 100, 2);

  assert.deepEqual([x, y], [150, 200]);
});

test('fmtG: signed with two decimals', () => {
  assert.equal(fmtG(2.614), '+2.61');
  assert.equal(fmtG(-3.95), '−3.95');
  assert.equal(fmtG(null), '—');
});
