import { test } from 'node:test';
import assert from 'node:assert/strict';

import { ColorSlots, LAP_COLORS } from '../colors.js';

test('palette order', () => {
  assert.deepEqual(LAP_COLORS, ['#3987e5', '#d95926', '#199e70', '#c98500']);
});

test('color slots stay with laps', () => {
  const slots = new ColorSlots();
  slots.assign('a');
  slots.assign('b');

  slots.release('a');

  // b keeps its colour; the freed first colour goes to the next lap
  assert.equal(slots.colorOf('b'), LAP_COLORS[1]);
  assert.equal(slots.assign('c'), LAP_COLORS[0]);
  assert.equal(slots.colorOf('a'), null);
});

test('assigning twice keeps the slot', () => {
  const slots = new ColorSlots();

  const first = slots.assign('a');
  const second = slots.assign('a');

  assert.equal(first, second);
});

test('fifth lap gets no color', () => {
  const slots = new ColorSlots();
  for (const id of ['a', 'b', 'c', 'd']) {
    slots.assign(id);
  }

  const fifth = slots.assign('e');

  assert.equal(fifth, null);
  assert.equal(slots.size, 4);
});
