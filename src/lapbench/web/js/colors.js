// Lap colours: fixed slot order, and a lap keeps its slot for as long as it stays ticked.

export const LAP_COLORS = ['#3987e5', '#d95926', '#199e70', '#c98500'];

export class ColorSlots {
  constructor() {
    // the lap id holding each colour, or null while the colour is free
    this.slots = new Array(LAP_COLORS.length).fill(null);
  }

  /** The lap's colour, taking the first free one if it has none yet; null when all are taken. */
  assign(id) {
    const existing = this.slots.indexOf(id);
    if (existing >= 0) return LAP_COLORS[existing];

    const free = this.slots.indexOf(null);
    if (free < 0) return null;

    this.slots[free] = id;
    return LAP_COLORS[free];
  }

  /** Free the lap's colour for the next lap to be ticked. */
  release(id) {
    const i = this.slots.indexOf(id);
    if (i >= 0) this.slots[i] = null;
  }

  /** The lap's colour, or null if it has none. */
  colorOf(id) {
    const i = this.slots.indexOf(id);
    return i >= 0 ? LAP_COLORS[i] : null;
  }

  /** How many colours are taken. */
  get size() {
    return this.slots.filter(Boolean).length;
  }
}
