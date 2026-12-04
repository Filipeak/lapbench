// Lap colours: fixed slot order, and a lap keeps its slot for as long as it stays ticked.

export const LAP_COLORS = ['#3987e5', '#d95926', '#199e70', '#c98500'];

export class ColorSlots {
  constructor() {
    this.slots = new Array(LAP_COLORS.length).fill(null);
  }

  assign(id) {
    const have = this.slots.indexOf(id);
    if (have >= 0) return LAP_COLORS[have];
    const free = this.slots.indexOf(null);
    if (free < 0) return null;
    this.slots[free] = id;
    return LAP_COLORS[free];
  }

  release(id) {
    const i = this.slots.indexOf(id);
    if (i >= 0) this.slots[i] = null;
  }

  colorOf(id) {
    const i = this.slots.indexOf(id);
    return i >= 0 ? LAP_COLORS[i] : null;
  }

  get size() {
    return this.slots.filter(Boolean).length;
  }
}
