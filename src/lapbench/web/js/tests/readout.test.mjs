import { test } from 'node:test';
import assert from 'node:assert/strict';

import { fmtCursorX, lapLabel, readoutHtml } from '../readout.js';

test('cursor label per mode', () => {
  assert.equal(fmtCursorX(1165.4, 'dist'), '1165 m');
  assert.equal(fmtCursorX(83.47, 'time'), '1:23.5');
});

test('lap label adds the date only when sessions differ', () => {
  const lap = { lap_number: 2, session_started: '2026-10-20T14:32:00' };

  assert.equal(lapLabel(lap, false), 'Lap 2');
  assert.equal(lapLabel(lap, true), 'Lap 2 · 20 Oct');
});

const meta = { lap_number: 2, session_id: 's', session_started: '2026-10-20T14:32:00' };

test('readout hides rows for channels no lap has', () => {
  const lap = {
    id: 'a',
    meta,
    color: '#3987e5',
    isRef: true,
    ch: { time: [0], dist: [0], speed: [100], x: [0], z: [0] },
    delta: null,
  };
  // the cursor sits on sample 0 of lap a
  const cursor = { a: 0 };

  const html = readoutHtml([lap], cursor);

  assert.ok(html.includes('Speed'));
  assert.ok(!html.includes('Throttle'));
  assert.ok(!html.includes('Gear'));
  assert.ok(!html.includes('RPM'));
});

test('readout shows a dash for a lap missing a channel another lap has', () => {
  const a = {
    id: 'a',
    meta,
    color: '#3987e5',
    isRef: true,
    ch: { speed: [100], throttle: [0.5] },
    delta: null,
  };
  const b = {
    id: 'b',
    meta,
    color: '#d95926',
    isRef: false,
    ch: { speed: [90] },
    delta: [0.1],
  };
  const cursor = { a: 0, b: 0 };

  const html = readoutHtml([a, b], cursor);

  assert.ok(html.includes('Throttle'));
  assert.ok(html.includes('—'));
});

test('readout shows front/rear slip for laps with wheel speeds', () => {
  const lap = {
    id: 'a',
    meta,
    color: '#3987e5',
    isRef: true,
    delta: null,
    ch: { speed: [100], wheel_fl: [50], wheel_fr: [98], wheel_rl: [100], wheel_rr: [101] },
  };
  const cursor = { a: 0 };

  const html = readoutHtml([lap], cursor);

  assert.ok(html.includes('Slip front'));
  assert.ok(html.includes('0.50/0.98'));
  assert.ok(html.includes('1.00/1.01'));
});

test('slip pairs are compact so four lap columns fit the panel', () => {
  const lap = {
    id: 'a',
    meta,
    color: '#3987e5',
    isRef: true,
    delta: null,
    ch: { speed: [100], wheel_fl: [50], wheel_fr: [98], wheel_rl: [100], wheel_rr: [101] },
  };
  const cursor = { a: 0 };

  const html = readoutHtml([lap], cursor);

  assert.ok(html.includes('<span class="sm">0.50/0.98</span>'));
});
