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
  pickWheelLap,
  slipRatio,
  yRange,
} from '../plots.js';

const spec = k => CHANNEL_SPECS.find(s => s.k === k);

test('channel order and heights match the approved screen', () => {
  assert.deepEqual(
    CHANNEL_SPECS.map(s => s.k),
    ['delta', 'speed', 'throttle', 'brake', 'slip', 'steer', 'gear', 'rpm'],
  );
  assert.deepEqual(
    CHANNEL_SPECS.map(s => s.h),
    [90, 150, 90, 90, 110, 100, 80, 90],
  );
});
test('yRange: fixed pedal range', () =>
  assert.deepEqual(yRange(spec('throttle'), [[0, 50, 100]]), [0, 105]));
test('yRange: symmetric steering (values already scaled)', () =>
  assert.deepEqual(
    yRange(spec('steer'), [[-50, 25]]).map(v => +v.toFixed(3)),
    [-57.5, 57.5],
  ));
test('yRange: symmetric delta ignores nulls', () =>
  assert.deepEqual(
    yRange(spec('delta'), [[null, -0.2, 0.4]]).map(v => +v.toFixed(3)),
    [-0.46, 0.46],
  ));
test('yRange: delta with no data is still a valid range', () =>
  assert.deepEqual(yRange(spec('delta'), []), [-1, 1]));
test('yRange: gear padded by half a gear', () =>
  assert.deepEqual(yRange(spec('gear'), [[1, 3, 5]]), [0.5, 5.5]));
test('yRange: auto range pads both ends', () => {
  const [lo, hi] = yRange(spec('speed'), [[100, 200]]);
  assert.ok(lo < 100 && hi > 200);
});
test('alignSeries pads with undefined (uPlot skips undefined when snapping hover dots)', () => {
  assert.deepEqual(
    alignSeries([
      [
        [0, 2, 4],
        [1, null, 3],
      ],
      [
        [1, 2],
        [9, 8],
      ],
    ]),
    [
      [0, 1, 2, 4],
      [1, undefined, null, 3],
      [undefined, 9, 8, undefined],
    ],
  );
});
test('availableSpecs: only channels some plotted lap has (delta always)', () => {
  const bare = { ch: { time: [0], dist: [0], speed: [0], x: [0], z: [0] } };
  assert.deepEqual(
    availableSpecs([bare]).map(s => s.k),
    ['delta', 'speed'],
  );
  const full = { ch: { ...bare.ch, throttle: [0], gear: [1] } };
  assert.deepEqual(
    availableSpecs([bare, full]).map(s => s.k),
    ['delta', 'speed', 'throttle', 'gear'],
  );
});
test('gear labels and splits', () => {
  assert.equal(fmtGear(-1), 'R');
  assert.equal(fmtGear(0), 'N');
  assert.equal(fmtGear(3), '3');
  assert.deepEqual(gearSplits(0.5, 5.5), [1, 2, 3, 4, 5]);
});
test('gear splits thin out when there is no room for every gear (8-speed car with R and N)', () => {
  assert.deepEqual(gearSplits(-1.5, 8.5, 5), [0, 2, 4, 6, 8]);
  assert.deepEqual(gearSplits(0.5, 5.5, 5), [1, 2, 3, 4, 5]);
});

const wheels = { wheel_fl: [1], wheel_fr: [1], wheel_rl: [1], wheel_rr: [1] };
test('slipRatio: wheel / car speed, blank below 10 km/h', () =>
  assert.deepEqual(slipRatio([50, 0, 100, null], [100, 5, 100, 100]), [0.5, null, 1, null]));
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
  assert.ok(!availableSpecs([bare]).some(s => s.k === 'slip'));
  assert.ok(availableSpecs([{ ch: { ...bare.ch, ...wheels } }]).some(s => s.k === 'slip'));
});
test('wheel styles: left violet, right pink, rears dashed', () => {
  assert.deepEqual(
    WHEEL_STYLES.map(w => [w.label, w.stroke, !!w.dash]),
    [
      ['FL', '#9085e9', false],
      ['FR', '#d55181', false],
      ['RL', '#9085e9', true],
      ['RR', '#d55181', true],
    ],
  );
});
test('distance axis labels carry as many decimals as the tick spacing needs (no repeats, no 250 m shown as 0.3)', () => {
  assert.deepEqual(axisLabels([0, 250, 500, 750], 250, 'dist'), [
    '0.00 km',
    '0.25 km',
    '0.50 km',
    '0.75 km',
  ]);
  assert.deepEqual(axisLabels([0, 50, 100], 50, 'dist'), ['0.00 km', '0.05 km', '0.10 km']);
  assert.deepEqual(axisLabels([1000, 2000], 1000, 'dist'), ['1 km', '2 km']);
});
test('time axis labels show tenths when ticks are closer than a second', () => {
  assert.deepEqual(axisLabels([60, 70, 80], 10, 'time'), ['1:00', '1:10', '1:20']);
  assert.deepEqual(axisLabels([12, 12.5, 13], 0.5, 'time'), ['0:12.0', '0:12.5', '0:13.0']);
  assert.deepEqual(axisLabels([0, 2.5, 5], 2.5, 'time'), ['0:00.0', '0:02.5', '0:05.0']);
});
test('time labels never show 60 seconds when a tick value carries float noise', () => {
  assert.deepEqual(axisLabels([119.99999], 10, 'time'), ['2:00']);
  assert.deepEqual(axisLabels([59.99999], 0.5, 'time'), ['1:00.0']);
});

test('visibleSpecs: available charts minus the hidden ones', async () => {
  const { visibleSpecs } = await import('../plots.js');
  const lap = {
    ch: { time: [0], dist: [0], speed: [0], x: [0], z: [0], throttle: [0], brake: [0] },
  };
  assert.deepEqual(
    visibleSpecs([lap], ['delta', 'throttle']).map(s => s.k),
    ['speed', 'brake'],
  );
  assert.deepEqual(
    visibleSpecs([lap], []).map(s => s.k),
    ['delta', 'speed', 'throttle', 'brake'],
  );
});

test('plotToggles: one per available chart, plus G-G when a lap has G data', async () => {
  const { plotToggles } = await import('../plots.js');
  const bare = { ch: { time: [0], dist: [0], speed: [0], x: [0], z: [0] } };
  assert.deepEqual(plotToggles([bare]), [
    { k: 'delta', name: 'Delta' },
    { k: 'speed', name: 'Speed' },
  ]);
  const withG = { ch: { ...bare.ch, g_lat: [0], g_lon: [0] } };
  assert.deepEqual(
    plotToggles([withG]).map(t => t.k),
    ['delta', 'speed', 'gg'],
  );
  assert.deepEqual(plotToggles([]), []);
});

test('hiddenFor: All shows every chart, None hides every available one', async () => {
  const { hiddenFor } = await import('../plots.js');
  const toggles = [{ k: 'delta' }, { k: 'speed' }, { k: 'gg' }];
  assert.deepEqual(hiddenFor('all', toggles), []);
  assert.deepEqual(hiddenFor('none', toggles), ['delta', 'speed', 'gg']);
});
