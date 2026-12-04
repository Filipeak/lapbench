// Thin wrappers over the JSON API.

async function getJSON(url) {
  const res = await fetch(url, { cache: 'no-store' });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return res.json();
}

const query = sel =>
  new URLSearchParams({
    source: sel.source,
    track: sel.track,
    layout: sel.layout,
    ...(sel.car != null ? { car: sel.car } : {}),
  });

export const getTracks = () => getJSON('/api/tracks');
export const getLaps = sel => getJSON(`/api/laps?${query(sel)}`);
export const getCorners = sel => getJSON(`/api/corners?${query(sel)}`);
export const getGeometry = sel =>
  getJSON(
    `/api/geometry?${new URLSearchParams({ source: sel.source, track: sel.track, layout: sel.layout })}`,
  );
export const getLapData = (id, refId) =>
  getJSON(
    `/api/laps/${encodeURIComponent(id)}/data${refId && refId !== id ? `?ref=${encodeURIComponent(refId)}` : ''}`,
  );
