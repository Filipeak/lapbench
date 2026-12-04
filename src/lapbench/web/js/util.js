// Small pure helpers shared by the UI modules.

const MINUS = '−';
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const HTML_ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

/** Index of the value in sorted `arr` closest to `v`. */
export function bsearchNearest(arr, v) {
  let lo = 0;
  let hi = arr.length - 1;
  if (hi <= 0) return 0;

  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (arr[mid] < v) lo = mid;
    else hi = mid;
  }

  return v - arr[lo] <= arr[hi] - v ? lo : hi;
}

/** Milliseconds as "m:ss.sss". */
export function fmtLapTime(ms) {
  const minutes = Math.floor(ms / 60000);
  const seconds = (ms - minutes * 60000) / 1000;
  const secondsText = seconds.toFixed(3).padStart(6, '0');
  return `${minutes}:${secondsText}`;
}

/** Seconds with an explicit sign: "+0.123", or a true minus sign for "−0.123". */
export function fmtDelta(s, digits = 3) {
  const sign = s < 0 ? MINUS : '+';
  return sign + Math.abs(s).toFixed(digits);
}

/** An ISO timestamp as "4 Dec · 14:05", read as written (no time zone conversion). */
export function fmtSessionHeader(iso) {
  const [date, time] = iso.split('T');
  const [, month, day] = date.split('-').map(Number);
  const monthName = MONTHS[month - 1];
  const hoursMinutes = time.slice(0, 5);
  return `${day} ${monthName} · ${hoursMinutes}`;
}

/** Seconds as "m:ss", the seconds rounded down. */
export function fmtClock(seconds) {
  const minutes = Math.floor(seconds / 60);
  const wholeSeconds = Math.floor(seconds - minutes * 60);
  const secondsText = String(wholeSeconds).padStart(2, '0');
  return `${minutes}:${secondsText}`;
}

export function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, c => HTML_ESCAPES[c]);
}
