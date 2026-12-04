// Thin wrappers over the JSON API.

/** GET a JSON endpoint; null for a 404, an error for any other failure. */
async function getJSON(url) {
  const res = await fetch(url, { cache: 'no-store' });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return res.json();
}

/** The track part of a selection as URL parameters. */
function trackParams(sel) {
  return new URLSearchParams({
    source: sel.source,
    track: sel.track,
    layout: sel.layout,
  });
}

/** The track and, when the selection names one, the car. */
function selectionParams(sel) {
  const params = trackParams(sel);
  if (sel.car != null) params.set('car', sel.car);
  return params;
}

export const getTracks = () => getJSON('/api/tracks');
export const getLaps = sel => getJSON(`/api/laps?${selectionParams(sel)}`);
export const getCorners = sel => getJSON(`/api/corners?${selectionParams(sel)}`);
export const getGeometry = sel => getJSON(`/api/geometry?${trackParams(sel)}`);

/** A lap's channels, plus its delta to `refId` when that is another lap. */
export function getLapData(id, refId) {
  const url = `/api/laps/${encodeURIComponent(id)}/data`;
  if (!refId || refId === id) return getJSON(url);

  return getJSON(`${url}?ref=${encodeURIComponent(refId)}`);
}
