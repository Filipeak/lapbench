import { test } from 'node:test';
import assert from 'node:assert/strict';
import { bboxForRange, boundsOf, fitBox, nearestIndex, zoomAt } from '../trackMap.js';

test('fitBox grows the short side around the centre', () => {
  assert.deepEqual(fitBox([0, 0, 100, 50], 1), [0, -25, 100, 100]);
  assert.deepEqual(fitBox([0, 0, 100, 100], 2), [-50, 0, 200, 100]);
});
test('zoomAt keeps the point under the pointer fixed', () => {
  assert.deepEqual(zoomAt([0, 0, 100, 100], 50, 50, 0.5), [25, 25, 50, 50]);
  assert.deepEqual(zoomAt([0, 0, 100, 100], 0, 0, 2), [0, 0, 200, 200]);
});
test('nearestIndex', () => {
  const r = nearestIndex([0, 10, 20], [0, 0, 0], 12, 1);
  assert.equal(r.i, 1);
  assert.ok(Math.abs(r.d - Math.hypot(2, 1)) < 1e-9);
});
test('bboxForRange covers only the requested window, padded', () => {
  const lap = { xs: [0, 100, 200, 300], x: [0, 10, 20, 1000], z: [0, 0, 10, 1000] };
  const [x, y, w, h] = bboxForRange([lap], 50, 250, 0.15, 10);
  assert.ok(x < 10 && x > -10 && x + w > 20 && x + w < 1000 && h < 100);
  assert.equal(bboxForRange([lap], 5000, 6000), null);
});
test('boundsOf skips nulls and missing arrays', () => {
  assert.deepEqual(boundsOf([{ x: [0, null, 10], z: [5, 1, -5] }, null]), [0, -5, 10, 10]);
  assert.equal(boundsOf([]), null);
});
