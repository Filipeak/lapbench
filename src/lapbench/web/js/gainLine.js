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
const MIN_SCALE = 2e-4; // s per m: 0.02 s over 100 m is the least that can paint a line bright

/** How fast the delta changes (s per m) over a window of `windowM` metres around each sample; + = losing time. */
export function gainRate(dist, delta, windowM = GAIN_WINDOW_M) {
  const n = dist.length,
    half = windowM / 2;
  const dl = new Array(n);
  let last = 0;
  for (let i = 0; i < n; i++) dl[i] = last = delta[i] ?? last; // fill gaps with the value before
  const out = new Array(n).fill(0);
  let lo = 0,
    hi = 0;
  for (let i = 0; i < n; i++) {
    while (lo < i && dist[lo] < dist[i] - half) lo++;
    if (hi < i) hi = i;
    while (hi + 1 < n && dist[hi + 1] <= dist[i] + half) hi++;
    const span = dist[hi] - dist[lo];
    out[i] = span > 1 ? (dl[hi] - dl[lo]) / span : 0;
  }
  return out;
}

/** The rate that counts as "fast": the 90th percentile of |rate|, never below MIN_SCALE. */
export function rateScale(rate) {
  const abs = rate.map(Math.abs).sort((a, b) => a - b);
  return Math.max(abs[Math.floor(abs.length * 0.9)] || 0, MIN_SCALE);
}

export const gainLevels = (rate, scale) =>
  rate.map(r => Math.max(-3, Math.min(3, Math.round((r / scale) * 3))) || 0);
