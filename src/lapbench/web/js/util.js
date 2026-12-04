// Small pure helpers shared by the UI modules.

const MINUS = '−';
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** Index of the value in sorted `arr` closest to `v`. */
export function bsearchNearest(arr, v) {
  let lo = 0,
    hi = arr.length - 1;
  if (hi <= 0) return 0;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (arr[mid] < v) lo = mid;
    else hi = mid;
  }
  return v - arr[lo] <= arr[hi] - v ? lo : hi;
}

export function fmtLapTime(ms) {
  const m = Math.floor(ms / 60000);
  const s = (ms - m * 60000) / 1000;
  return `${m}:${s.toFixed(3).padStart(6, '0')}`;
}

export function fmtDelta(s, digits = 3) {
  return (s < 0 ? MINUS : '+') + Math.abs(s).toFixed(digits);
}

export function fmtSessionHeader(iso) {
  const [date, time] = iso.split('T');
  const [, month, day] = date.split('-').map(Number);
  return `${day} ${MONTHS[month - 1]} · ${time.slice(0, 5)}`;
}

export function fmtClock(seconds) {
  const m = Math.floor(seconds / 60);
  return `${m}:${String(Math.floor(seconds - m * 60)).padStart(2, '0')}`;
}

export function escapeHtml(text) {
  return String(text).replace(
    /[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
}
