import { test } from 'node:test';
import assert from 'node:assert/strict';
import { CHANNEL_SPECS, alignSeries, availableSpecs, fmtGear, gearSplits, yRange } from '../plots.js';

const spec = k => CHANNEL_SPECS.find(s => s.k === k);

test('channel order and heights match the approved screen', () => {
  assert.deepEqual(CHANNEL_SPECS.map(s => s.k), ['delta', 'speed', 'throttle', 'brake', 'steer', 'gear', 'rpm']);
  assert.deepEqual(CHANNEL_SPECS.map(s => s.h), [90, 150, 90, 90, 100, 80, 90]);
});
test('yRange: fixed pedal range', () => assert.deepEqual(yRange(spec('throttle'), [[0, 50, 100]]), [0, 105]));
test('yRange: symmetric steering (values already scaled)', () =>
  assert.deepEqual(yRange(spec('steer'), [[-50, 25]]).map(v => +v.toFixed(3)), [-57.5, 57.5]));
test('yRange: symmetric delta ignores nulls', () =>
  assert.deepEqual(yRange(spec('delta'), [[null, -0.2, 0.4]]).map(v => +v.toFixed(3)), [-0.46, 0.46]));
test('yRange: delta with no data is still a valid range', () => assert.deepEqual(yRange(spec('delta'), []), [-1, 1]));
test('yRange: gear padded by half a gear', () => assert.deepEqual(yRange(spec('gear'), [[1, 3, 5]]), [0.5, 5.5]));
test('yRange: auto range pads both ends', () => {
  const [lo, hi] = yRange(spec('speed'), [[100, 200]]);
  assert.ok(lo < 100 && hi > 200);
});
test('alignSeries pads with undefined (uPlot skips undefined when snapping hover dots)', () => {
  assert.deepEqual(alignSeries([[[0, 2, 4], [1, null, 3]], [[1, 2], [9, 8]]]),
    [[0, 1, 2, 4], [1, undefined, null, 3], [undefined, 9, 8, undefined]]);
});
test('availableSpecs: only channels some plotted lap has (delta always)', () => {
  const bare = { ch: { time: [0], dist: [0], speed: [0], x: [0], z: [0] } };
  assert.deepEqual(availableSpecs([bare]).map(s => s.k), ['delta', 'speed']);
  const full = { ch: { ...bare.ch, throttle: [0], gear: [1] } };
  assert.deepEqual(availableSpecs([bare, full]).map(s => s.k), ['delta', 'speed', 'throttle', 'gear']);
});
test('gear labels and splits', () => {
  assert.equal(fmtGear(-1), 'R'); assert.equal(fmtGear(0), 'N'); assert.equal(fmtGear(3), '3');
  assert.deepEqual(gearSplits(0.5, 5.5), [1, 2, 3, 4, 5]);
});
