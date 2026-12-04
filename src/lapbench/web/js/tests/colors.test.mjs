import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ColorSlots, LAP_COLORS } from '../colors.js';

test('palette order', () =>
  assert.deepEqual(LAP_COLORS, ['#3987e5', '#d95926', '#199e70', '#c98500']));
test('color slots stay with laps', () => {
  const s = new ColorSlots();
  s.assign('a');
  s.assign('b');
  s.release('a');
  assert.equal(s.colorOf('b'), LAP_COLORS[1]);
  assert.equal(s.assign('c'), LAP_COLORS[0]);
  assert.equal(s.colorOf('a'), null);
});
test('assigning twice keeps the slot', () => {
  const s = new ColorSlots();
  assert.equal(s.assign('a'), s.assign('a'));
});
test('fifth lap gets no color', () => {
  const s = new ColorSlots();
  ['a', 'b', 'c', 'd'].forEach(id => s.assign(id));
  assert.equal(s.assign('e'), null);
  assert.equal(s.size, 4);
});
