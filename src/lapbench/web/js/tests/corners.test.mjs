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
const row = (time, extra = {}) => ({
  time,
  entry: 200,
  min: 100,
  min_at: 500,
  exit: 250,
  brake_at: 400,
  full_at: 600,
  ...extra,
});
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
  assert.equal(pickCornerLap(laps, ['a', 'b', 'c'], 'a', 'c'), 'c');
  assert.equal(pickCornerLap(laps, ['a', 'c', 'b'], 'a', null), 'b');
  assert.equal(pickCornerLap(laps, ['a', 'b'], 'a', 'gone'), 'b');
  assert.equal(pickCornerLap(laps, ['a'], 'a', null), 'a');
  assert.equal(pickCornerLap(laps, [], null, null), null);
});

test('comparing with the reference needs another lap', () => {
  assert.equal(effectiveVs('ref', 'b', 'a'), 'ref');
  assert.equal(effectiveVs('ref', 'a', 'a'), 'best');
  assert.equal(effectiveVs('best', 'b', 'a'), 'best');
});

test('rows: lap minus comparison, against the reference or the best of each corner', () => {
  const vsRef = cornerRows(corners, 'b', 'ref', 'a');
  assert.deepEqual(
    vsRef.map(r => Number(r.delta.toFixed(3))),
    [0.4, 0.05, -0.3],
  );
  assert.deepEqual(
    vsRef.map(r => r.cmpLap),
    ['a', 'a', 'a'],
  );
  const vsBest = cornerRows(corners, 'c', 'best', 'a');
  assert.equal(vsBest[0].delta, null);
  assert.deepEqual(
    vsBest.map(r => r.cmpLap),
    ['a', 'a', 'b'],
  );
});

test('sorted by loss, missing deltas last', () => {
  const rows = cornerRows(corners, 'c', 'best', 'a');
  assert.deepEqual(
    sortByLoss(rows).map(r => r.i),
    [2, 1, 0],
  );
});

test('brake and throttle shifts read as earlier / later', () => {
  assert.equal(fmtShift(410, 400), '10 m later');
  assert.equal(fmtShift(388, 400), '12 m earlier');
  assert.equal(fmtShift(401, 400), 'same');
  assert.equal(fmtShift(null, 400), '—');
});

test('markers: corners only, all named, coloured by loss / gain, the biggest strong', () => {
  const ms = markers(
    cornerRows(
      { ...corners, laps: { ...corners.laps, b: [row(4.8), row(6.75), row(11.39)] } },
      'b',
      'ref',
      'a',
    ),
    2,
  );
  assert.deepEqual(
    ms.map(m => m.i),
    [0, 2],
  );
  assert.deepEqual(
    ms.map(m => m.color),
    ['#e66767', '#6b7380'],
  );
  assert.deepEqual(
    ms.map(m => m.label),
    ['Village', 'Club'],
  );
  assert.deepEqual(
    ms.map(m => m.strong),
    [true, false],
  );
  assert.ok(ms[0].r > ms[1].r && ms[1].selected);
});

const colorOf = id => ({ a: '#3987e5', b: '#d95926' })[id] ?? null;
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
  assert.match(cornerModel(state({ ticked: [] }), colorOf, null).empty, /Tick a lap/);
  assert.match(cornerModel(state({ corners: null }), colorOf, 'a').empty, /Finding/);
  assert.match(
    cornerModel(state({ corners: { ...corners, corners: [] } }), colorOf, 'a').empty,
    /No corners/,
  );
});

test('model: one ticked lap falls back to the best of each corner', () => {
  const m = cornerModel(state({ ticked: ['a'] }), colorOf, 'a');
  assert.equal(m.vs, 'best');
  assert.equal(m.cmpColor, BEST_COLOR);
  assert.equal(m.canRef, false);
});

test('header: lap picker without the reference, compare switch, theoretical best', () => {
  const m = cornerModel(state(), colorOf, 'a');
  const ctl = cornerControlsHtml(m);
  assert.match(ctl, /data-vs="ref" class="on"/);
  assert.ok(!ctl.includes('value="a"'), 'the reference is not offered as the lap to analyse');
  assert.match(cornerTheoHtml(m), /1:29\.500.*1\.445 s under your best lap/);
  assert.equal(cornerControlsHtml(cornerModel(state({ ticked: [] }), colorOf, null)), '');
});

test('list: worst corner first, straights muted', () => {
  const html = cornerListHtml(cornerModel(state(), colorOf, 'a'));
  assert.ok(html.indexOf('Village') < html.indexOf('Club'));
  assert.match(html, /class="corner straight/);
});

test('card: biggest loss without a corner, the two runs side by side with one', () => {
  assert.match(
    cornerCardHtml(cornerModel(state(), colorOf, 'a')),
    /Most time lost<\/span> Village/,
  );
  const html = cornerCardHtml(cornerModel(state({ corner: 0 }), colorOf, 'a'));
  assert.match(html, /cc-delta mono pos">\+0\.400 s/);
  assert.match(html, /10 m later/);
  assert.match(html, /Lap 12 · 21 Oct vs Lap 9 · 3 Nov/);
  const best = cornerCardHtml(
    cornerModel(state({ corner: 2, cornerVs: 'best', cornerLap: 'a' }), colorOf, 'a'),
  );
  assert.match(best, /Best here:<\/span> Lap 12 · 21 Oct <span class="hint">· in the plots/);
});

test('consistency: clean laps only, best and median per corner', () => {
  const [village, , club] = consistency(corners, laps);
  assert.deepEqual([village.n, village.best, village.median], [2, 4.4, 4.6]);
  assert.deepEqual(
    club.times.map(t => t.lap),
    ['b', 'a'],
  );
});

test('rows carry the typical gap to the best; sorting by it', () => {
  const rows = cornerRows(corners, 'b', 'ref', 'a', consistency(corners, laps));
  assert.deepEqual(
    rows.map(r => Number(r.typical.toFixed(3))),
    [0.2, 0.025, 0.15],
  );
  assert.deepEqual(
    sortRows(rows, 'typical').map(r => r.i),
    [0, 2, 1],
  );
  assert.deepEqual(
    sortRows(rows, 'loss').map(r => r.i),
    sortByLoss(rows).map(r => r.i),
  );
});

test('slip reads as wheels and percent', () => {
  assert.equal(fmtSlip({ wheels: 'FR', at: 733, slip: 54, m: 25.4 }), 'FR 54 %');
  assert.equal(fmtSlip(null), 'none');
  assert.equal(fmtSlip(undefined), '—');
});

const slipped = {
  ...corners,
  laps: {
    ...corners.laps,
    a: [row(4.4, { lockup: null, spin: null }), row(6.7), row(11.4)],
    b: [
      row(4.8, { lockup: { wheels: 'FR', at: 733, slip: 54, m: 25.4 }, spin: null }),
      row(6.75),
      row(11.1),
    ],
  },
};

test('list: header sorts, lock-up tag on the analysed lap', () => {
  const html = cornerListHtml(
    cornerModel(state({ corners: slipped, cornerSort: 'typical' }), colorOf, 'a'),
  );
  assert.match(html, /data-sort="loss"/);
  assert.match(html, /data-sort="typical" class="on"/);
  assert.match(html, /class="slip lock"[^>]*>lock-up</);
  assert.match(html, /\+0\.200/);
});

test('card: lock-up row and the clean-lap strip', () => {
  const html = cornerCardHtml(cornerModel(state({ corners: slipped, corner: 0 }), colorOf, 'a'));
  assert.match(
    html,
    /Lock-up<\/td><td class="num[^"]*">none<\/td><td class="num[^"]*"[^>]*>FR 54 %/,
  );
  assert.match(html, /Your 2 clean laps here/);
  assert.equal((html.match(/class="dot/g) || []).length, 2);
});
