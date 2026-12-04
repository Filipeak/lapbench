// Colouring a lap's racing line by where it gains or loses time against the reference lap.

// level −3 (gaining fast) .. 0 (level) .. +3 (losing fast)
export const GAIN_COLORS = [
  '#3fbf6f',
  '#58a873',
  '#6d8b78',
  '#5a626e',
  '#8f6f72',
  '#bb6a6b',
  '#e66767',
];

export const GAIN_WINDOW_M = 30;

// s per m: 0.02 s over 100 m is the least that can paint a line bright
const MIN_SCALE = 2e-4;

/**
 * How fast the delta changes (s per m) over a window of `windowM` metres around each sample;
 * positive means losing time.
 */
export function gainRate(dist, delta, windowM = GAIN_WINDOW_M) {
  const n = dist.length;
  const half = windowM / 2;

  // fill gaps in the delta with the value before them
  const filled = new Array(n);
  let last = 0;
  for (let i = 0; i < n; i++) {
    last = delta[i] ?? last;
    filled[i] = last;
  }

  // slide the window [lo, hi] along the lap, keeping it within `half` metres of sample i
  const rate = new Array(n).fill(0);
  let lo = 0;
  let hi = 0;
  for (let i = 0; i < n; i++) {
    while (lo < i && dist[lo] < dist[i] - half) lo++;
    if (hi < i) hi = i;
    while (hi + 1 < n && dist[hi + 1] <= dist[i] + half) hi++;

    const span = dist[hi] - dist[lo];
    rate[i] = span > 1 ? (filled[hi] - filled[lo]) / span : 0;
  }

  return rate;
}

/** The rate that counts as "fast": the 90th percentile of |rate|, never below MIN_SCALE. */
export function rateScale(rate) {
  const sorted = rate.map(Math.abs).sort((a, b) => a - b);
  const p90 = sorted[Math.floor(sorted.length * 0.9)] || 0;
  return Math.max(p90, MIN_SCALE);
}

/** Each rate as a whole level from −3 to +3, where ±3 means `scale` or faster. */
export function gainLevels(rate, scale) {
  return rate.map(r => {
    const level = Math.round((r / scale) * 3);
    const clamped = Math.max(-3, Math.min(3, level));

    // turns −0 and NaN into 0
    return clamped || 0;
  });
}
