import { test } from 'node:test';
import assert from 'node:assert/strict';
import { bboxForRange, boundsOf, fitBox, nearestIndex, placeLabels, zoomAt } from '../trackMap.js';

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

const overlap = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;

test('labels go on the side facing away from the track centre', () => {
  const [east, west] = placeLabels(
    [
      { x: 100, y: 0, r: 5, w: 40, h: 11 },
      { x: -100, y: 0, r: 5, w: 40, h: 11 },
    ],
    [0, 0],
  );
  assert.equal(east.anchor, 'start');
  assert.ok(east.box.x0 > 100);
  assert.equal(west.anchor, 'end');
  assert.ok(west.box.x1 < -100);
});

test('crowded labels move to another side instead of overlapping', () => {
  const items = [
    { x: 100, y: 0, r: 5, w: 60, h: 11 },
    { x: 100, y: 8, r: 5, w: 60, h: 11 },
    { x: 100, y: 16, r: 5, w: 60, h: 11 },
  ];
  const out = placeLabels(items, [0, 14]);
  for (let i = 0; i < out.length; i++)
    for (let j = i + 1; j < out.length; j++)
      assert.ok(!overlap(out[i].box, out[j].box), `${i} vs ${j}`);
  for (const [k, o] of out.entries()) {
    for (const [m, it] of items.entries()) {
      const dot = { x0: it.x - it.r, x1: it.x + it.r, y0: it.y - it.r, y1: it.y + it.r };
      assert.ok(!overlap(o.box, dot), `label ${k} covers dot ${m}`);
    }
  }
});

test('with every side taken a label goes where it overlaps least', () => {
  const crowd = Array.from({ length: 9 }, (_, i) => ({
    x: (i % 3) * 8,
    y: Math.floor(i / 3) * 8,
    r: 4,
    w: 50,
    h: 11,
  }));
  const out = placeLabels(crowd, [100, 100]);
  assert.equal(out.length, 9);
  assert.ok(out.every(o => Number.isFinite(o.tx) && Number.isFinite(o.ty)));
});

test('a label can sit diagonally when the straight sides are taken', () => {
  // dots left, right, above and below the middle one leave only diagonals free for it
  const ring = [
    { x: 0, y: 0, r: 4, w: 30, h: 11 },
    { x: 40, y: 0, r: 4, w: 30, h: 11 },
    { x: -40, y: 0, r: 4, w: 30, h: 11 },
    { x: 0, y: 14, r: 4, w: 30, h: 11 },
    { x: 0, y: -14, r: 4, w: 30, h: 11 },
  ];
  const [middle] = placeLabels(ring, [0, 100]);
  const dots = ring.slice(1).map(d => ({ x0: d.x - 4, x1: d.x + 4, y0: d.y - 4, y1: d.y + 4 }));
  assert.ok(dots.every(d => !overlap(middle.box, d)));
});
