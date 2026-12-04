// The Laps panel: session groups, compare ticks (max 4), reference lap, tags.

import { escapeHtml, fmtDelta, fmtLapTime, fmtSessionHeader } from './util.js';

export const MAX_TICKED = 4;
const TAG_CLASS = { best: 'best', 'session best': 'sbest', 'track limits': 'bad' };

/** Personal best plus the newest session's best; falls back to the newest lap. */
export function defaultTicks(laps) {
  const best = laps.find(l => l.tags.includes('best'));
  const sessionBest = laps.find(l => l.tags.includes('session best'));
  const ids = [best, sessionBest].filter(Boolean).map(l => l.id);
  return ids.length ? ids : laps.slice(0, 1).map(l => l.id);
}

/** The chosen reference if it is ticked, else the fastest valid ticked lap, else the first ticked. */
export function pickReference(laps, ticked, chosen) {
  if (chosen && ticked.includes(chosen)) return chosen;
  const tickedLaps = laps.filter(l => ticked.includes(l.id));
  const valid = tickedLaps.filter(l => l.valid).sort((a, b) => a.lap_time_ms - b.lap_time_ms);
  return (valid[0] || tickedLaps[0] || {}).id ?? null;
}

export function renderLapsPanel(tbody, state, colors) {
  const { laps, sessions, ticked } = state.get();
  const refId = pickReference(laps, ticked, state.get().refId);
  const ref = laps.find(l => l.id === refId);
  const full = ticked.length >= MAX_TICKED;
  const rows = [];
  for (const s of sessions) {
    rows.push(
      `<tr class="sess"><td colspan="5">${escapeHtml(fmtSessionHeader(s.started))}</td></tr>`,
    );
    for (const lap of laps.filter(l => l.session_id === s.id)) {
      const on = ticked.includes(lap.id);
      const color = colors.colorOf(lap.id);
      const tags = lap.tags.map(
        t => `<span class="tag ${TAG_CLASS[t] || ''}">${escapeHtml(t)}</span>`,
      );
      if (lap.id === refId) tags.unshift('<span class="tag ref">ref</span>');
      const gap =
        !ref || lap.id === refId ? '—' : fmtDelta((lap.lap_time_ms - ref.lap_time_ms) / 1000);
      const disabled = !on && full;
      rows.push(`<tr class="lap ${on ? '' : 'off'}" data-id="${escapeHtml(lap.id)}">
        <td><input type="checkbox" ${on ? 'checked' : ''} ${disabled ? 'disabled title="Compare up to 4 laps"' : ''} aria-label="Compare lap ${lap.lap_number}">${color ? `<span class="sw" style="background:${color}"></span>` : ''}</td>
        <td>Lap ${lap.lap_number}</td><td class="num">${fmtLapTime(lap.lap_time_ms)}</td><td class="num">${gap}</td><td>${tags.join('')}</td></tr>`);
    }
  }
  tbody.innerHTML = rows.join('');
}

export function bindLapsPanel(tbody, state, colors) {
  const toggle = (id, makeRef) => {
    const { ticked, refId } = state.get();
    if (ticked.includes(id) && !makeRef) {
      colors.release(id);
      state.set({ ticked: ticked.filter(t => t !== id), refId: refId === id ? null : refId });
    } else if (!ticked.includes(id)) {
      if (ticked.length >= MAX_TICKED || !colors.assign(id)) return;
      state.set({ ticked: [...ticked, id], ...(makeRef ? { refId: id } : {}) });
    } else if (makeRef) {
      state.set({ refId: id });
    }
  };
  tbody.addEventListener('click', e => {
    const row = e.target.closest('tr.lap');
    if (!row) return;
    if (e.target.matches('input[type=checkbox]')) {
      e.preventDefault(); // re-render decides the checked state
      toggle(row.dataset.id, false);
    } else {
      toggle(row.dataset.id, true);
    }
  });
  state.on(['laps', 'sessions', 'ticked', 'refId'], () => renderLapsPanel(tbody, state, colors));
}
