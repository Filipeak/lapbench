import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fmtCursorX, lapLabel } from '../readout.js';

test('cursor label per mode', () => {
  assert.equal(fmtCursorX(1165.4, 'dist'), '1165 m');
  assert.equal(fmtCursorX(83.47, 'time'), '1:23.5');
});
test('lap label adds the date only when sessions differ', () => {
  const lap = { lap_number: 2, session_started: '2026-10-20T14:32:00' };
  assert.equal(lapLabel(lap, false), 'Lap 2');
  assert.equal(lapLabel(lap, true), 'Lap 2 \u00b7 20 Oct');
});
