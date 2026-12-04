import { test } from 'node:test';
import assert from 'node:assert/strict';

import { bboxForRange, boundsOf, fitBox, nearestIndex, placeLabels, zoomAt } from '../trackMap.js';

// True when two boxes { x0, x1, y0, y1 } intersect.
function overlap(a, b) {
  return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
}

// The square a marker dot { x, y, r } covers.
function dotBox({ x, y, r }) {
  return { x0: x - r, x1: x + r, y0: y - r, y1: y + r };
}

test('fitBox grows the short side around the centre', () => {
  // boxes are [x, y, w, h]; the second argument is the aspect ratio to fit
  assert.deepEqual(fitBox([0, 0, 100, 50], 1), [0, -25, 100, 100]);
  assert.deepEqual(fitBox([0, 0, 100, 100], 2), [-50, 0, 200, 100]);
});

test('zoomAt keeps the point under the pointer fixed', () => {
  assert.deepEqual(zoomAt([0, 0, 100, 100], 50, 50, 0.5), [25, 25, 50, 50]);
  assert.deepEqual(zoomAt([0, 0, 100, 100], 0, 0, 2), [0, 0, 200, 200]);
});

test('nearestIndex', () => {
  const xs = [0, 10, 20];
  const zs = [0, 0, 0];

  const nearest = nearestIndex(xs, zs, 12, 1);

  assert.equal(nearest.i, 1);
  assert.ok(Math.abs(nearest.d - Math.hypot(2, 1)) < 1e-9);
});

test('bboxForRange covers only the requested window, padded', () => {
  // the last sample is far away, outside the 50..250 window
  const lap = { xs: [0, 100, 200, 300], x: [0, 10, 20, 1000], z: [0, 0, 10, 1000] };

  const [x, y, w, h] = bboxForRange([lap], 50, 250, 0.15, 10);

  // the box spans the samples inside the window (x 10..20) plus some padding, not the outlier
  assert.ok(x < 10);
  assert.ok(x > -10);
  assert.ok(x + w > 20);
  assert.ok(x + w < 1000);
  assert.ok(h < 100);
  assert.equal(bboxForRange([lap], 5000, 6000), null);
});

test('boundsOf skips nulls and missing arrays', () => {
  const line = { x: [0, null, 10], z: [5, 1, -5] };

  assert.deepEqual(boundsOf([line, null]), [0, -5, 10, 10]);
  assert.equal(boundsOf([]), null);
});

test('labels go on the side facing away from the track centre', () => {
  const eastDot = { x: 100, y: 0, r: 5, w: 40, h: 11 };
  const westDot = { x: -100, y: 0, r: 5, w: 40, h: 11 };
  const trackCentre = [0, 0];

  const [east, west] = placeLabels([eastDot, westDot], trackCentre);

  assert.equal(east.anchor, 'start');
  assert.ok(east.box.x0 > 100);
  assert.equal(west.anchor, 'end');
  assert.ok(west.box.x1 < -100);
});

test('crowded labels move to another side instead of overlapping', () => {
  // three dots stacked 8 px apart, closer than a label is tall
  const items = [
    { x: 100, y: 0, r: 5, w: 60, h: 11 },
    { x: 100, y: 8, r: 5, w: 60, h: 11 },
    { x: 100, y: 16, r: 5, w: 60, h: 11 },
  ];

  const labels = placeLabels(items, [0, 14]);

  // no two labels overlap
  for (let i = 0; i < labels.length; i++) {
    for (let j = i + 1; j < labels.length; j++) {
      assert.ok(!overlap(labels[i].box, labels[j].box), `${i} vs ${j}`);
    }
  }

  // and no label covers a dot
  for (const [k, label] of labels.entries()) {
    for (const [m, item] of items.entries()) {
      assert.ok(!overlap(label.box, dotBox(item)), `label ${k} covers dot ${m}`);
    }
  }
});

test('with every side taken a label goes where it overlaps least', () => {
  // a 3 x 3 grid of dots 8 px apart: no label can sit clear of them
  const crowd = Array.from({ length: 9 }, (_, i) => {
    const column = i % 3;
    const row = Math.floor(i / 3);
    return { x: column * 8, y: row * 8, r: 4, w: 50, h: 11 };
  });

  const labels = placeLabels(crowd, [100, 100]);

  assert.equal(labels.length, 9);
  assert.ok(labels.every(label => Number.isFinite(label.tx) && Number.isFinite(label.ty)));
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

  const neighbours = ring.slice(1).map(dotBox);
  assert.ok(neighbours.every(d => !overlap(middle.box, d)));
});
