// The Corners view: "where the time goes" list, corner markers for the map, and the corner card.
// Pure functions of the app state, so they are tested without a browser.

import { lapLabel } from './readout.js';
import { escapeHtml, fmtDelta, fmtLapTime } from './util.js';

export const BEST_COLOR = '#b7a6ff';
const SAME_M = 3;                 // brake / throttle points closer than this count as the same
const FLAT_S = 0.02;              // gains and losses under this are neither red nor green

/** The lap the view analyses: the chosen one if ticked, else the fastest ticked lap that is not the reference, else the reference. */
export function pickCornerLap(laps, ticked, refId, chosen) {
  if (chosen && ticked.includes(chosen)) return chosen;
  const others = laps.filter(l => ticked.includes(l.id) && l.id !== refId).sort((a, b) => a.lap_time_ms - b.lap_time_ms);
  return others[0]?.id ?? (ticked.includes(refId) ? refId : null);
}

/** Comparing with the reference needs a lap other than the reference; otherwise it is the best of each corner. */
export const effectiveVs = (vs, lapId, refId) => (vs === 'ref' && lapId && refId && lapId !== refId ? 'ref' : 'best');

/** One row per corner: the lap's metrics, the comparison's, and delta = lap - comparison time (s). */
export function cornerRows(corners, lapId, vs, refId) {
  return corners.corners.map((c, i) => {
    const lap = corners.laps[lapId]?.[i] ?? null;
    const cmp = (vs === 'ref' ? corners.laps[refId]?.[i] : corners.best[i]) ?? null;
    const delta = lap?.time != null && cmp?.time != null ? lap.time - cmp.time : null;
    return { ...c, i, lap, cmp, cmpLap: vs === 'ref' ? refId : cmp?.lap ?? null, delta };
  });
}

/** Biggest loss first; corners without a delta last, in track order. */
export function sortByLoss(rows) {
  return [...rows].sort((a, b) => (a.delta == null) - (b.delta == null) || (b.delta ?? 0) - (a.delta ?? 0) || a.i - b.i);
}

/** Where the lap brakes (or goes flat out) compared with the comparison: "12 m earlier", "5 m later", "same". */
export function fmtShift(lapAt, cmpAt) {
  if (lapAt == null || cmpAt == null) return '—';
  const d = Math.round(lapAt - cmpAt);
  return Math.abs(d) < SAME_M ? 'same' : `${Math.abs(d)} m ${d > 0 ? 'later' : 'earlier'}`;
}

const tone = d => (d == null || Math.abs(d) < FLAT_S ? 'flat' : d > 0 ? 'pos' : 'neg');
const maxLoss = rows => Math.max(0.05, ...rows.map(r => Math.abs(r.delta ?? 0)));

/** Map markers for the corners (not straights): red = the lap loses time here, green = gains, bigger = more.
 *  Every corner is named; the biggest gains and losses are `strong` (brighter labels). */
export function markers(rows, selected) {
  const top = maxLoss(rows);
  const strong = new Set(rows.filter(r => !r.straight && r.delta != null && Math.abs(r.delta) >= 0.05)
    .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta)).slice(0, 4).map(r => r.i));
  return rows.filter(r => !r.straight && r.x != null && r.z != null).map(r => ({
    i: r.i, x: r.x, z: r.z, selected: r.i === selected,
    color: { pos: '#e66767', neg: '#3fbf6f', flat: '#6b7380' }[tone(r.delta)],
    r: 4 + 6 * Math.min(1, Math.abs(r.delta ?? 0) / top),
    label: shortName(r.name), strong: strong.has(r.i),
  }));
}

export const shortName = name => name.replace(/\s+(Corner|Curve)$/i, '');

/**
 * Everything the list and the card show, from the app state.
 * s: state values; colorOf: lap id -> colour; refId: the reference lap.
 */
export function cornerModel(s, colorOf, refId) {
  const { corners, laps, ticked } = s;
  if (!ticked.length) return { empty: 'Tick a lap to see where it gains and loses time.' };
  if (!corners) return { empty: 'Finding corners…' };
  if (!corners.corners.length) return { empty: 'No corners found: this lap has no real braking zones.' };
  const lapId = pickCornerLap(laps, ticked, refId, s.cornerLap);
  const vs = effectiveVs(s.cornerVs, lapId, refId);
  const rows = cornerRows(corners, lapId, vs, refId);
  const meta = id => laps.find(l => l.id === id);
  const multi = new Set(laps.filter(l => ticked.includes(l.id)).map(l => l.session_id)).size > 1;
  const label = id => (meta(id) ? lapLabel(meta(id), multi) : 'lap');
  const bestLap = meta(corners.best_lap);
  return {
    lapId, vs, refId, rows, sorted: sortByLoss(rows), top: maxLoss(rows), selected: s.corner,
    kind: corners.kind, theoretical: corners.theoretical_best, bestLapMs: bestLap?.lap_time_ms ?? null,
    lapLabel: label(lapId), lapColor: colorOf(lapId),
    cmpLabel: vs === 'ref' ? label(refId) : 'Best', cmpColor: vs === 'ref' ? colorOf(refId) : BEST_COLOR,
    refLabel: refId ? label(refId) : null, canRef: ticked.some(id => id !== refId) && ticked.includes(refId),
    choices: ticked.filter(id => vs === 'best' || id !== refId).map(id => ({ id, label: label(id), color: colorOf(id) })),
    datedLabel: id => (meta(id) ? lapLabel(meta(id), true) : id),
    ticked,
  };
}

const sw = color => `<span class="sw" style="background:${color}"></span>`;

/** Panel header: which lap is analysed, and what it is compared with. */
export function cornerControlsHtml(m) {
  if (m.empty) return '';
  const options = m.choices.map(c => `<option value="${escapeHtml(c.id)}" ${c.id === m.lapId ? 'selected' : ''}>${escapeHtml(c.label)}</option>`).join('');
  return `${sw(m.lapColor)}<select id="corner-lap" class="chip" aria-label="Lap to analyse">${options}</select>
    <span class="hint">vs</span>
    <span class="seg" id="corner-vs" role="group" aria-label="Compare with">
      <button data-vs="ref" class="${m.vs === 'ref' ? 'on' : ''}" ${m.canRef ? '' : 'disabled title="Tick a second lap to compare two laps"'}>${escapeHtml(m.refLabel || 'Reference')}</button><button data-vs="best" class="${m.vs === 'best' ? 'on' : ''}">Best per corner</button>
    </span>`;
}

export function cornerTheoHtml(m) {
  if (m.empty) return '';
  if (m.theoretical == null) return '<span class="hint">Theoretical best needs a clean lap</span>';
  const under = m.bestLapMs ? `<span class="hint"> · ${(m.bestLapMs / 1000 - m.theoretical).toFixed(3)} s under your best lap</span>` : '';
  return `<span class="hint" title="Your best time in every corner, from any clean lap, added up">Theoretical best</span> <b class="mono">${fmtLapTime(Math.round(m.theoretical * 1000))}</b>${under}`;
}

/** "Where the time goes": every corner, biggest loss first. */
export function cornerListHtml(m) {
  if (m.empty) return `<div class="none">${escapeHtml(m.empty)}</div>`;
  const rows = m.sorted.map(r => {
    const w = r.delta == null ? 0 : Math.min(1, Math.abs(r.delta) / m.top) * 50;
    const bar = `<span class="cbar"><i class="${tone(r.delta)}" style="${r.delta > 0 ? 'left' : 'right'}:50%;width:${w.toFixed(1)}%"></i></span>`;
    return `<tr class="corner ${r.straight ? 'straight' : ''} ${r.i === m.selected ? 'sel' : ''}" data-i="${r.i}">
      <td class="cn">${escapeHtml(shortName(r.name))}</td><td class="cb">${bar}</td><td class="num ${tone(r.delta)}">${r.delta == null ? '—' : fmtDelta(r.delta)}</td></tr>`;
  }).join('');
  const note = m.kind === 'detected' ? '<div class="hint cl-note">No corner names for this track: corners found in your fastest lap.</div>' : '';
  return `<div class="cl-scroll"><table class="cl">${rows}</table></div>${note}`;
}

const intOr = v => (v == null ? '—' : String(Math.round(v)));
const kmh = (a, b) => {
  if (a == null || b == null) return '';
  const d = Math.round(b) - Math.round(a);
  return `${d === 0 ? '±' : d > 0 ? '+' : '−'}${Math.abs(d)} km/h`;
};
const shift = (lapAt, cmpAt) => (lapAt == null || cmpAt == null ? '' : fmtShift(lapAt, cmpAt));

/** The selected corner, the two runs side by side; with none selected, the biggest loss and gain. */
export function cornerCardHtml(m) {
  if (m.empty) return '';
  const r = m.rows[m.selected];
  if (!r) {
    const real = sortByLoss(m.rows.filter(x => x.delta != null));
    const line = (x, what) => (x && Math.abs(x.delta) >= FLAT_S
      ? `<div class="cc-line"><span class="hint">${what}</span> ${escapeHtml(shortName(x.name))} <span class="mono ${tone(x.delta)}">${fmtDelta(x.delta)} s</span></div>` : '');
    const gain = real.at(-1);
    return `<div class="cc-empty"><div class="hint">Click a corner in the list or on the map.</div>${line(real[0], 'Most time lost')}${line(gain?.delta < 0 ? gain : null, 'Most time gained')}</div>`;
  }
  const { lap, cmp } = r;
  const val = (row, k, dec = 0) => (row?.[k] == null ? '—' : dec ? row[k].toFixed(dec) : intOr(row[k]));
  const tr = (label, k, diff, dec) => `<tr><td class="k">${label}</td><td class="num">${val(cmp, k, dec)}</td><td class="num">${val(lap, k, dec)}</td><td class="d">${diff}</td></tr>`;
  const vsWhat = m.vs === 'ref' ? escapeHtml(m.cmpLabel) : 'your best here';
  let setOn = '';
  if (m.vs === 'best' && r.cmpLap) {
    const action = r.cmpLap === m.lapId ? '' : m.ticked.includes(r.cmpLap) ? ' <span class="hint">· in the plots</span>'
      : ` <button class="btn" data-tick="${escapeHtml(r.cmpLap)}" ${m.ticked.length >= 4 ? 'disabled title="Compare up to 4 laps"' : ''}>Show in plots</button>`;
    setOn = `<div class="cc-set"><span class="hint">Best here:</span> ${escapeHtml(m.datedLabel(r.cmpLap))}${r.cmpLap === m.lapId ? ' <span class="hint">(this lap)</span>' : ''}${action}</div>`;
  }
  return `<div class="cc-h">
      <div><div class="cc-name">${escapeHtml(r.name)}</div><div class="hint">${escapeHtml(m.lapLabel)} vs ${vsWhat} · ${Math.round(r.start)}–${Math.round(r.end)} m</div></div>
      <div class="cc-delta mono ${tone(r.delta)}">${r.delta == null ? '—' : `${fmtDelta(r.delta)} s`}</div>
    </div>
    <table class="cc-t">
      <tr class="hd"><th></th><th>${sw(m.cmpColor)}${escapeHtml(m.cmpLabel)}</th><th>${sw(m.lapColor)}${escapeHtml(m.lapLabel)}</th><th></th></tr>
      ${tr('Time (s)', 'time', '', 3)}
      ${tr('Entry speed', 'entry', kmh(cmp?.entry, lap?.entry))}
      ${tr('Slowest', 'min', kmh(cmp?.min, lap?.min))}
      ${tr('Exit speed', 'exit', kmh(cmp?.exit, lap?.exit))}
      ${tr('Braking at (m)', 'brake_at', shift(lap?.brake_at, cmp?.brake_at))}
      ${tr('Full throttle at (m)', 'full_at', shift(lap?.full_at, cmp?.full_at))}
    </table>${setOn}`;
}
