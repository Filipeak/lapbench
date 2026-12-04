import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  BEST_COLOR,
  consistency,
  cornerCardHtml,
  cornerControlsHtml,
  cornerListHtml,
  cornerModel,
  cornerRows,
  cornerTheoHtml,
  effectiveVs,
  fmtShift,
  fmtSlip,
  markers,
  pickCornerLap,
  sortByLoss,
  sortRows,
} from '../corners.js';

// Three laps: a is the fastest; b and c come from an older session, and c is invalid.
const laps = [
  {
    id: 'a',
    session_id: 's1',
    session_started: '2026-11-03T14:45:25',
    lap_number: 9,
    lap_time_ms: 90945,
    valid: true,
  },
  {
    id: 'b',
    session_id: 's2',
    session_started: '2026-10-21T16:21:51',
    lap_number: 12,
    lap_time_ms: 91198,
    valid: true,
  },
  {
    id: 'c',
    session_id: 's2',
    session_started: '2026-10-21T16:21:51',
    lap_number: 7,
    lap_time_ms: 92749,
    valid: false,
  },
];

// One lap's run through one corner: its time (s), entry / minimum / exit speeds, and where it
// braked, reached the minimum and was back on full throttle. `extra` overrides any of them.
function row(time, extra = {}) {
  return {
    time,
    entry: 200,
    min: 100,
    min_at: 500,
    exit: 250,
    brake_at: 400,
    full_at: 600,
    ...extra,
  };
}

// Two corners with a straight between them. Per corner, a vs b: b loses 0.4 s at Village and
// 0.05 s on the straight, then gains 0.3 s at Club. Lap c has no time for Village.
const corners = {
  kind: 'sections',
  best_lap: 'a',
  theoretical_best: 89.5,
  corners: [
    { name: 'Village Corner', start: 0, end: 300, straight: false, x: 1, z: 2 },
    { name: 'Hangar Straight', start: 300, end: 700, straight: true, x: 3, z: 4 },
    { name: 'Club Corner', start: 700, end: 1000, straight: false, x: 5, z: 6 },
  ],
  laps: {
    a: [row(4.4), row(6.7), row(11.4)],
    b: [row(4.8, { brake_at: 410 }), row(6.75), row(11.1)],
    c: [null, row(7), row(12)],
  },
  best: [
    { lap: 'a', ...row(4.4) },
    { lap: 'a', ...row(6.7) },
    { lap: 'b', ...row(11.1) },
  ],
};

test('analysed lap: chosen if ticked, else fastest non-reference, else the reference', () => {
  // arguments: laps, ticked ids, reference id, the lap the driver chose to analyse
  assert.equal(pickCornerLap(laps, ['a', 'b', 'c'], 'a', 'c'), 'c');
  assert.equal(pickCornerLap(laps, ['a', 'c', 'b'], 'a', null), 'b');
  assert.equal(pickCornerLap(laps, ['a', 'b'], 'a', 'gone'), 'b');
  assert.equal(pickCornerLap(laps, ['a'], 'a', null), 'a');
  assert.equal(pickCornerLap(laps, [], null, null), null);
});

test('comparing with the reference needs another lap', () => {
  // arguments: the comparison asked for, the analysed lap, the reference
  assert.equal(effectiveVs('ref', 'b', 'a'), 'ref');
  assert.equal(effectiveVs('ref', 'a', 'a'), 'best');
  assert.equal(effectiveVs('best', 'b', 'a'), 'best');
});

test('rows: lap minus comparison, against the reference or the best of each corner', () => {
  const vsRef = cornerRows(corners, 'b', 'ref', 'a');
  const vsRefDeltas = vsRef.map(r => Number(r.delta.toFixed(3)));
  const vsRefLaps = vsRef.map(r => r.cmpLap);

  assert.deepEqual(vsRefDeltas, [0.4, 0.05, -0.3]);
  assert.deepEqual(vsRefLaps, ['a', 'a', 'a']);

  const vsBest = cornerRows(corners, 'c', 'best', 'a');
  const vsBestLaps = vsBest.map(r => r.cmpLap);

  assert.equal(vsBest[0].delta, null);
  assert.deepEqual(vsBestLaps, ['a', 'a', 'b']);
});

test('sorted by loss, missing deltas last', () => {
  const rows = cornerRows(corners, 'c', 'best', 'a');

  const order = sortByLoss(rows).map(r => r.i);

  assert.deepEqual(order, [2, 1, 0]);
});

test('brake and throttle shifts read as earlier / later', () => {
  assert.equal(fmtShift(410, 400), '10 m later');
  assert.equal(fmtShift(388, 400), '12 m earlier');
  assert.equal(fmtShift(401, 400), 'same');
  assert.equal(fmtShift(null, 400), '—');
});

test('markers: corners only, all named, coloured by loss / gain, the biggest strong', () => {
  // b still loses 0.4 s at Village, but now gains only 0.01 s at Club
  const lapB = [row(4.8), row(6.75), row(11.39)];
  const nearlyEvenAtClub = { ...corners, laps: { ...corners.laps, b: lapB } };
  const rows = cornerRows(nearlyEvenAtClub, 'b', 'ref', 'a');
  const selected = 2;

  const marks = markers(rows, selected);

  const indices = marks.map(m => m.i);
  const colours = marks.map(m => m.color);
  const labels = marks.map(m => m.label);
  const strong = marks.map(m => m.strong);

  assert.deepEqual(indices, [0, 2]);
  assert.deepEqual(colours, ['#e66767', '#6b7380']);
  assert.deepEqual(labels, ['Village', 'Club']);
  assert.deepEqual(strong, [true, false]);
  assert.ok(marks[0].r > marks[1].r);
  assert.ok(marks[1].selected);
});

const LAP_COLOURS = { a: '#3987e5', b: '#d95926' };
const colorOf = id => LAP_COLOURS[id] ?? null;

// The app state the corner views read, with `over` replacing any of its values.
const state = over => ({
  corners,
  laps,
  ticked: ['a', 'b'],
  cornerLap: null,
  cornerVs: 'ref',
  corner: null,
  ...over,
});

test('model: empty states', () => {
  const noCorners = { ...corners, corners: [] };

  const nothingTicked = cornerModel(state({ ticked: [] }), colorOf, null);
  const stillLoading = cornerModel(state({ corners: null }), colorOf, 'a');
  const noneFound = cornerModel(state({ corners: noCorners }), colorOf, 'a');

  assert.match(nothingTicked.empty, /Tick a lap/);
  assert.match(stillLoading.empty, /Finding/);
  assert.match(noneFound.empty, /No corners/);
});

test('model: one ticked lap falls back to the best of each corner', () => {
  const model = cornerModel(state({ ticked: ['a'] }), colorOf, 'a');

  assert.equal(model.vs, 'best');
  assert.equal(model.cmpColor, BEST_COLOR);
  assert.equal(model.canRef, false);
});

test('header: lap picker without the reference, compare switch, theoretical best', () => {
  const model = cornerModel(state(), colorOf, 'a');

  const controls = cornerControlsHtml(model);

  assert.match(controls, /data-vs="ref" class="on"/);
  assert.ok(!controls.includes('value="a"'), 'the reference is not offered as the lap to analyse');

  // the theoretical best (89.5 s) against a's 90.945 s
  const theo = cornerTheoHtml(model);
  assert.match(theo, /1:29\.500.*1\.445 s under your best lap/);

  const nothingTicked = cornerModel(state({ ticked: [] }), colorOf, null);
  assert.equal(cornerControlsHtml(nothingTicked), '');
});

test('list: worst corner first, straights muted', () => {
  const model = cornerModel(state(), colorOf, 'a');

  const html = cornerListHtml(model);

  assert.ok(html.indexOf('Village') < html.indexOf('Club'));
  assert.match(html, /class="corner straight/);
});

test('card: biggest loss without a corner, the two runs side by side with one', () => {
  // no corner selected: the card points at the biggest loss
  const overview = cornerCardHtml(cornerModel(state(), colorOf, 'a'));
  assert.match(overview, /Most time lost<\/span> Village/);

  // Village selected: b against the reference a
  const village = cornerCardHtml(cornerModel(state({ corner: 0 }), colorOf, 'a'));
  assert.match(village, /cc-delta mono pos">\+0\.400 s/);
  assert.match(village, /10 m later/);
  assert.match(village, /Lap 12 · 21 Oct vs Lap 9 · 3 Nov/);

  // Club selected, lap a against the best there (b's)
  const clubVsBest = state({ corner: 2, cornerVs: 'best', cornerLap: 'a' });
  const best = cornerCardHtml(cornerModel(clubVsBest, colorOf, 'a'));
  assert.match(best, /Best here:<\/span> Lap 12 · 21 Oct <span class="hint">· in the plots/);
});

test('consistency: clean laps only, best and median per corner', () => {
  // c is invalid, so only a and b count
  const [village, , club] = consistency(corners, laps);

  const clubLaps = club.times.map(t => t.lap);

  assert.deepEqual([village.n, village.best, village.median], [2, 4.4, 4.6]);
  assert.deepEqual(clubLaps, ['b', 'a']);
});

test('rows carry the typical gap to the best; sorting by it', () => {
  const spread = consistency(corners, laps);
  const rows = cornerRows(corners, 'b', 'ref', 'a', spread);

  const typical = rows.map(r => Number(r.typical.toFixed(3)));
  const byTypical = sortRows(rows, 'typical').map(r => r.i);
  const byLoss = sortRows(rows, 'loss').map(r => r.i);
  const lossOrder = sortByLoss(rows).map(r => r.i);

  assert.deepEqual(typical, [0.2, 0.025, 0.15]);
  assert.deepEqual(byTypical, [0, 2, 1]);
  assert.deepEqual(byLoss, lossOrder);
});

test('slip reads as wheels and percent', () => {
  const lockUp = { wheels: 'FR', at: 733, slip: 54, m: 25.4 };

  // null: measured, no slip; undefined: not measured
  assert.equal(fmtSlip(lockUp), 'FR 54 %');
  assert.equal(fmtSlip(null), 'none');
  assert.equal(fmtSlip(undefined), '—');
});

// Lap b locks its front right at Village; lap a was measured there and did not slip.
const frontRightLockUp = { wheels: 'FR', at: 733, slip: 54, m: 25.4 };
const slipped = {
  ...corners,
  laps: {
    ...corners.laps,
    a: [row(4.4, { lockup: null, spin: null }), row(6.7), row(11.4)],
    b: [row(4.8, { lockup: frontRightLockUp, spin: null }), row(6.75), row(11.1)],
  },
};

test('list: header sorts, lock-up tag on the analysed lap', () => {
  const sortedByTypical = state({ corners: slipped, cornerSort: 'typical' });

  const html = cornerListHtml(cornerModel(sortedByTypical, colorOf, 'a'));

  assert.match(html, /data-sort="loss"/);
  assert.match(html, /data-sort="typical" class="on"/);
  assert.match(html, /class="slip lock"[^>]*>lock-up</);
  assert.match(html, /\+0\.200/);
});

test('card: lock-up row and the clean-lap strip', () => {
  const villageSelected = state({ corners: slipped, corner: 0 });

  const html = cornerCardHtml(cornerModel(villageSelected, colorOf, 'a'));

  // a's cell reads "none", b's the lock-up
  const lockUpRow = /Lock-up<\/td><td class="num[^"]*">none<\/td><td class="num[^"]*"[^>]*>FR 54 %/;
  const dots = html.match(/class="dot/g) || [];
  assert.match(html, lockUpRow);
  assert.match(html, /Your 2 clean laps here/);
  assert.equal(dots.length, 2);
});
