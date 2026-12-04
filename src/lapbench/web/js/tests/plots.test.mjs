import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  CHANNEL_SPECS,
  WHEEL_STYLES,
  alignSeries,
  availableSpecs,
  axisLabels,
  fmtGear,
  gearSplits,
  hiddenFor,
  pickWheelLap,
  plotToggles,
  slipRatio,
  visibleSpecs,
  yRange,
} from '../plots.js';

const spec = k => CHANNEL_SPECS.find(s => s.k === k);

test('channel order and heights match the approved screen', () => {
  const keys = CHANNEL_SPECS.map(s => s.k);
  const heights = CHANNEL_SPECS.map(s => s.h);

  assert.deepEqual(keys, ['delta', 'speed', 'throttle', 'brake', 'slip', 'steer', 'gear', 'rpm']);
  assert.deepEqual(heights, [90, 150, 90, 90, 110, 100, 80, 90]);
});

test('yRange: fixed pedal range', () => {
  assert.deepEqual(yRange(spec('throttle'), [[0, 50, 100]]), [0, 105]);
});

test('yRange: symmetric steering (values already scaled)', () => {
  const range = yRange(spec('steer'), [[-50, 25]]);

  const rounded = range.map(v => +v.toFixed(3));

  assert.deepEqual(rounded, [-57.5, 57.5]);
});

test('yRange: symmetric delta ignores nulls', () => {
  const range = yRange(spec('delta'), [[null, -0.2, 0.4]]);

  const rounded = range.map(v => +v.toFixed(3));

  assert.deepEqual(rounded, [-0.46, 0.46]);
});

test('yRange: delta with no data is still a valid range', () => {
  assert.deepEqual(yRange(spec('delta'), []), [-1, 1]);
});

test('yRange: gear padded by half a gear', () => {
  assert.deepEqual(yRange(spec('gear'), [[1, 3, 5]]), [0.5, 5.5]);
});

test('yRange: auto range pads both ends', () => {
  const [lo, hi] = yRange(spec('speed'), [[100, 200]]);

  assert.ok(lo < 100);
  assert.ok(hi > 200);
});

test('alignSeries pads with undefined (uPlot skips undefined when snapping hover dots)', () => {
  // two series as [xs, ys]; the second starts later and ends sooner
  const firstXs = [0, 2, 4];
  const firstYs = [1, null, 3];
  const secondXs = [1, 2];
  const secondYs = [9, 8];

  const aligned = alignSeries([
    [firstXs, firstYs],
    [secondXs, secondYs],
  ]);

  // the merged xs, then each series' ys on them
  assert.deepEqual(aligned, [
    [0, 1, 2, 4],
    [1, undefined, null, 3],
    [undefined, 9, 8, undefined],
  ]);
});

test('availableSpecs: only channels some plotted lap has (delta always)', () => {
  const bare = { ch: { time: [0], dist: [0], speed: [0], x: [0], z: [0] } };
  const full = { ch: { ...bare.ch, throttle: [0], gear: [1] } };

  const bareOnly = availableSpecs([bare]).map(s => s.k);
  const bareAndFull = availableSpecs([bare, full]).map(s => s.k);

  assert.deepEqual(bareOnly, ['delta', 'speed']);
  assert.deepEqual(bareAndFull, ['delta', 'speed', 'throttle', 'gear']);
});

test('gear labels and splits', () => {
  assert.equal(fmtGear(-1), 'R');
  assert.equal(fmtGear(0), 'N');
  assert.equal(fmtGear(3), '3');
  assert.deepEqual(gearSplits(0.5, 5.5), [1, 2, 3, 4, 5]);
});

test('gear splits thin out when there is no room for every gear (8-speed car with R and N)', () => {
  // at most 5 ticks
  assert.deepEqual(gearSplits(-1.5, 8.5, 5), [0, 2, 4, 6, 8]);
  assert.deepEqual(gearSplits(0.5, 5.5, 5), [1, 2, 3, 4, 5]);
});

const wheels = { wheel_fl: [1], wheel_fr: [1], wheel_rl: [1], wheel_rr: [1] };

test('slipRatio: wheel / car speed, blank below 10 km/h', () => {
  const wheelSpeed = [50, 0, 100, null];
  const carSpeed = [100, 5, 100, 100];

  assert.deepEqual(slipRatio(wheelSpeed, carSpeed), [0.5, null, 1, null]);
});

test('pickWheelLap: chosen if plotted with wheels, else the reference, else any lap with wheels', () => {
  const a = { id: 'a', isRef: true, ch: { speed: [1], ...wheels } };
  const b = { id: 'b', isRef: false, ch: { speed: [1], ...wheels } };
  const bare = { id: 'c', isRef: true, ch: { speed: [1] } };

  assert.equal(pickWheelLap([a, b], 'b'), 'b');
  assert.equal(pickWheelLap([a, b], 'zzz'), 'a');
  assert.equal(pickWheelLap([bare, b], null), 'b');
  assert.equal(pickWheelLap([bare], 'c'), null);
});

test('slip chart appears only for laps with wheel speeds', () => {
  const bare = { ch: { time: [0], dist: [0], speed: [0], x: [0], z: [0] } };
  const withWheels = { ch: { ...bare.ch, ...wheels } };

  const hasSlip = plotted => availableSpecs(plotted).some(s => s.k === 'slip');

  assert.ok(!hasSlip([bare]));
  assert.ok(hasSlip([withWheels]));
});

test('wheel styles: left violet, right pink, rears dashed', () => {
  const styles = WHEEL_STYLES.map(w => [w.label, w.stroke, !!w.dash]);

  assert.deepEqual(styles, [
    ['FL', '#9085e9', false],
    ['FR', '#d55181', false],
    ['RL', '#9085e9', true],
    ['RR', '#d55181', true],
  ]);
});

test('distance axis labels carry as many decimals as the tick spacing needs (no repeats, no 250 m shown as 0.3)', () => {
  const quarters = axisLabels([0, 250, 500, 750], 250, 'dist');
  const fifties = axisLabels([0, 50, 100], 50, 'dist');
  const wholeKm = axisLabels([1000, 2000], 1000, 'dist');

  assert.deepEqual(quarters, ['0.00 km', '0.25 km', '0.50 km', '0.75 km']);
  assert.deepEqual(fifties, ['0.00 km', '0.05 km', '0.10 km']);
  assert.deepEqual(wholeKm, ['1 km', '2 km']);
});

test('time axis labels show tenths when ticks are closer than a second', () => {
  const tenSeconds = axisLabels([60, 70, 80], 10, 'time');
  const halfSeconds = axisLabels([12, 12.5, 13], 0.5, 'time');
  const twoAndAHalf = axisLabels([0, 2.5, 5], 2.5, 'time');

  assert.deepEqual(tenSeconds, ['1:00', '1:10', '1:20']);
  assert.deepEqual(halfSeconds, ['0:12.0', '0:12.5', '0:13.0']);
  assert.deepEqual(twoAndAHalf, ['0:00.0', '0:02.5', '0:05.0']);
});

test('time labels never show 60 seconds when a tick value carries float noise', () => {
  assert.deepEqual(axisLabels([119.99999], 10, 'time'), ['2:00']);
  assert.deepEqual(axisLabels([59.99999], 0.5, 'time'), ['1:00.0']);
});

test('visibleSpecs: available charts minus the hidden ones', () => {
  const lap = {
    ch: { time: [0], dist: [0], speed: [0], x: [0], z: [0], throttle: [0], brake: [0] },
  };

  const someHidden = visibleSpecs([lap], ['delta', 'throttle']).map(s => s.k);
  const noneHidden = visibleSpecs([lap], []).map(s => s.k);

  assert.deepEqual(someHidden, ['speed', 'brake']);
  assert.deepEqual(noneHidden, ['delta', 'speed', 'throttle', 'brake']);
});

test('plotToggles: one per available chart, plus G-G when a lap has G data', () => {
  const bare = { ch: { time: [0], dist: [0], speed: [0], x: [0], z: [0] } };
  const withG = { ch: { ...bare.ch, g_lat: [0], g_lon: [0] } };

  const bareToggles = plotToggles([bare]);
  const withGKeys = plotToggles([withG]).map(t => t.k);

  assert.deepEqual(bareToggles, [
    { k: 'delta', name: 'Delta' },
    { k: 'speed', name: 'Speed' },
  ]);
  assert.deepEqual(withGKeys, ['delta', 'speed', 'gg']);
  assert.deepEqual(plotToggles([]), []);
});

test('hiddenFor: All shows every chart, None hides every available one', () => {
  const toggles = [{ k: 'delta' }, { k: 'speed' }, { k: 'gg' }];

  assert.deepEqual(hiddenFor('all', toggles), []);
  assert.deepEqual(hiddenFor('none', toggles), ['delta', 'speed', 'gg']);
});
