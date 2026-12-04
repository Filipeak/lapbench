// The Laps panel: session groups, compare ticks (max 4), reference lap, tags.

import { escapeHtml, fmtDelta, fmtLapTime, fmtSessionHeader } from './util.js';

export const MAX_TICKED = 4;
const TAG_CLASS = { best: 'best', 'session best': 'sbest', 'track limits': 'bad' };

/** Personal best plus the newest session's best; falls back to the newest lap. */
export function defaultTicks(laps) {
  const best = laps.find(lap => lap.tags.includes('best'));
  const sessionBest = laps.find(lap => lap.tags.includes('session best'));
  const ids = [best, sessionBest].filter(Boolean).map(lap => lap.id);
  if (ids.length) return ids;

  // laps come newest first; none at all gives no ticks
  return laps.slice(0, 1).map(lap => lap.id);
}

/**
 * The chosen reference if it is ticked, else the fastest valid ticked lap, else the first ticked.
 */
export function pickReference(laps, ticked, chosen) {
  if (chosen && ticked.includes(chosen)) return chosen;

  const tickedLaps = laps.filter(lap => ticked.includes(lap.id));
  const validByTime = tickedLaps
    .filter(lap => lap.valid)
    .sort((a, b) => a.lap_time_ms - b.lap_time_ms);

  const pick = validByTime[0] || tickedLaps[0];
  return pick?.id ?? null;
}

/**
 * One lap's table row. on: ticked; color: its compare colour or null; ref: the reference lap, if
 * any; full: as many laps are ticked as can be.
 */
function lapRowHtml(lap, { on, color, refId, ref, full }) {
  const isRef = lap.id === refId;

  // a ticked lap can always be unticked, but no more can be ticked once the panel is full
  const checked = on ? 'checked' : '';
  const disabled = !on && full ? 'disabled title="Compare up to 4 laps"' : '';
  const label = `Compare lap ${lap.lap_number}`;
  const checkbox = `<input type="checkbox" ${checked} ${disabled} aria-label="${label}">`;
  const swatch = color ? `<span class="sw" style="background:${color}"></span>` : '';

  // gap to the reference lap, in seconds
  let gap = '—';
  if (ref && !isRef) gap = fmtDelta((lap.lap_time_ms - ref.lap_time_ms) / 1000);

  const tags = lap.tags.map(tag => {
    const cls = TAG_CLASS[tag] || '';
    return `<span class="tag ${cls}">${escapeHtml(tag)}</span>`;
  });
  if (isRef) tags.unshift('<span class="tag ref">ref</span>');

  const rowClass = on ? '' : 'off';
  return (
    `<tr class="lap ${rowClass}" data-id="${escapeHtml(lap.id)}">` +
    `<td>${checkbox}${swatch}</td>` +
    `<td>Lap ${lap.lap_number}</td>` +
    `<td class="num">${fmtLapTime(lap.lap_time_ms)}</td>` +
    `<td class="num">${gap}</td>` +
    `<td>${tags.join('')}</td>` +
    '</tr>'
  );
}

export function renderLapsPanel(tbody, state, colors) {
  const { laps, sessions, ticked } = state.get();
  const refId = pickReference(laps, ticked, state.get().refId);
  const ref = laps.find(lap => lap.id === refId);
  const full = ticked.length >= MAX_TICKED;

  const rows = [];
  for (const session of sessions) {
    const header = escapeHtml(fmtSessionHeader(session.started));
    rows.push(`<tr class="sess"><td colspan="5">${header}</td></tr>`);

    const sessionLaps = laps.filter(lap => lap.session_id === session.id);
    for (const lap of sessionLaps) {
      const on = ticked.includes(lap.id);
      const color = colors.colorOf(lap.id);
      rows.push(lapRowHtml(lap, { on, color, refId, ref, full }));
    }
  }

  tbody.innerHTML = rows.join('');
}

export function bindLapsPanel(tbody, state, colors) {
  /** Tick or untick a lap; with makeRef, tick it if needed and make it the reference instead. */
  function toggle(id, makeRef) {
    const { ticked, refId } = state.get();

    if (!ticked.includes(id)) {
      if (ticked.length >= MAX_TICKED || !colors.assign(id)) return;

      const patch = { ticked: [...ticked, id] };
      if (makeRef) patch.refId = id;
      state.set(patch);
    } else if (makeRef) {
      state.set({ refId: id });
    } else {
      colors.release(id);
      state.set({
        ticked: ticked.filter(other => other !== id),
        refId: refId === id ? null : refId,
      });
    }
  }

  tbody.addEventListener('click', e => {
    const row = e.target.closest('tr.lap');
    if (!row) return;

    if (e.target.matches('input[type=checkbox]')) {
      // the checkbox ticks or unticks; the re-render decides its checked state
      e.preventDefault();
      toggle(row.dataset.id, false);
    } else {
      // anywhere else on the row makes the lap the reference
      toggle(row.dataset.id, true);
    }
  });

  state.on(['laps', 'sessions', 'ticked', 'refId'], () => renderLapsPanel(tbody, state, colors));
}
