// The Corners view: "where the time goes" list, corner markers for the map, and the corner card.
// Pure functions of the app state, so they are tested without a browser.

import { lapLabel } from './readout.js';
import { escapeHtml, fmtDelta, fmtLapTime } from './util.js';

export const BEST_COLOR = '#b7a6ff';
const SAME_M = 3; // brake / throttle points closer than this count as the same
const FLAT_S = 0.02; // gains and losses under this are neither red nor green

/** The lap the view analyses: the chosen one if ticked, else the fastest ticked lap that is not the reference, else the reference. */
export function pickCornerLap(laps, ticked, refId, chosen) {
  if (chosen && ticked.includes(chosen)) return chosen;
  const others = laps
    .filter(l => ticked.includes(l.id) && l.id !== refId)
    .sort((a, b) => a.lap_time_ms - b.lap_time_ms);
  return others[0]?.id ?? (ticked.includes(refId) ? refId : null);
}

/** Comparing with the reference needs a lap other than the reference; otherwise it is the best of each corner. */
export const effectiveVs = (vs, lapId, refId) =>
  vs === 'ref' && lapId && refId && lapId !== refId ? 'ref' : 'best';

/** Per corner, every clean lap's time there (fastest first), the best and the median. */
export function consistency(corners, laps) {
  const clean = new Set(laps.filter(l => l.valid && !l.out_lap && !l.in_lap).map(l => l.id));
  return corners.corners.map((c, i) => {
    const times = Object.entries(corners.laps)
      .filter(([id, rows]) => clean.has(id) && rows[i]?.time != null)
      .map(([lap, rows]) => ({ lap, time: rows[i].time }))
      .sort((a, b) => a.time - b.time);
    const n = times.length,
      mid = n >> 1;
    const median = !n
      ? null
      : n % 2
        ? times[mid].time
        : (times[mid - 1].time + times[mid].time) / 2;
    return { n, best: times[0]?.time ?? null, median, times };
  });
}

/** One row per corner: the lap's metrics, the comparison's, delta = lap - comparison time (s), and
 *  typical = how far a typical clean lap is from the best there (median - best; needs 2 clean laps). */
export function cornerRows(corners, lapId, vs, refId, cons = []) {
  return corners.corners.map((c, i) => {
    const lap = corners.laps[lapId]?.[i] ?? null;
    const cmp = (vs === 'ref' ? corners.laps[refId]?.[i] : corners.best[i]) ?? null;
    const delta = lap?.time != null && cmp?.time != null ? lap.time - cmp.time : null;
    const k = cons[i];
    const typical = k && k.n >= 2 ? k.median - k.best : null;
    return {
      ...c,
      i,
      lap,
      cmp,
      cmpLap: vs === 'ref' ? refId : (cmp?.lap ?? null),
      delta,
      typical,
      cons: k ?? null,
    };
  });
}

/** Biggest loss first; corners without a delta last, in track order. */
export function sortByLoss(rows) {
  return [...rows].sort(
    (a, b) => (a.delta == null) - (b.delta == null) || (b.delta ?? 0) - (a.delta ?? 0) || a.i - b.i,
  );
}

/** Sort by time lost ('loss') or by the typical gap to your best ('typical'), biggest first. */
export function sortRows(rows, by) {
  if (by !== 'typical') return sortByLoss(rows);
  return [...rows].sort(
    (a, b) =>
      (a.typical == null) - (b.typical == null) || (b.typical ?? 0) - (a.typical ?? 0) || a.i - b.i,
  );
}

/** A slip event as "FR 54 %"; null = measured, none; undefined = the lap has no wheel speeds. */
export const fmtSlip = ev =>
  ev === undefined ? '—' : ev === null ? 'none' : `${ev.wheels} ${ev.slip} %`;
const WHEEL_NAMES = { FL: 'front-left', FR: 'front-right', RL: 'rear-left', RR: 'rear-right' };
const slipTitle = (ev, what) =>
  `${ev.wheels
    .split(' ')
    .map(w => WHEEL_NAMES[w] || w)
    .join(' + ')} ${what}: ` +
  `${ev.slip} % slip for ${Math.round(ev.m)} m from ${Math.round(ev.at)} m`;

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
  const strong = new Set(
    rows
      .filter(r => !r.straight && r.delta != null && Math.abs(r.delta) >= 0.05)
      .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))
      .slice(0, 4)
      .map(r => r.i),
  );
  return rows
    .filter(r => !r.straight && r.x != null && r.z != null)
    .map(r => ({
      i: r.i,
      x: r.x,
      z: r.z,
      selected: r.i === selected,
      color: { pos: '#e66767', neg: '#3fbf6f', flat: '#6b7380' }[tone(r.delta)],
      r: 4 + 6 * Math.min(1, Math.abs(r.delta ?? 0) / top),
      label: shortName(r.name),
      strong: strong.has(r.i),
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
  if (!corners.corners.length)
    return { empty: 'No corners found: this lap has no real braking zones.' };
  const lapId = pickCornerLap(laps, ticked, refId, s.cornerLap);
  const vs = effectiveVs(s.cornerVs, lapId, refId);
  const rows = cornerRows(corners, lapId, vs, refId, consistency(corners, laps));
  const sortBy = s.cornerSort === 'typical' ? 'typical' : 'loss';
  const meta = id => laps.find(l => l.id === id);
  const multi = new Set(laps.filter(l => ticked.includes(l.id)).map(l => l.session_id)).size > 1;
  const label = id => (meta(id) ? lapLabel(meta(id), multi) : 'lap');
  const bestLap = meta(corners.best_lap);
  return {
    lapId,
    vs,
    refId,
    rows,
    sortBy,
    sorted: sortRows(rows, sortBy),
    top: maxLoss(rows),
    selected: s.corner,
    kind: corners.kind,
    theoretical: corners.theoretical_best,
    bestLapMs: bestLap?.lap_time_ms ?? null,
    lapLabel: label(lapId),
    lapColor: colorOf(lapId),
    cmpLabel: vs === 'ref' ? label(refId) : 'Best',
    cmpColor: vs === 'ref' ? colorOf(refId) : BEST_COLOR,
    refLabel: refId ? label(refId) : null,
    canRef: ticked.some(id => id !== refId) && ticked.includes(refId),
    choices: ticked
      .filter(id => vs === 'best' || id !== refId)
      .map(id => ({ id, label: label(id), color: colorOf(id) })),
    datedLabel: id => (meta(id) ? lapLabel(meta(id), true) : id),
    ticked,
  };
}

const sw = color => `<span class="sw" style="background:${color}"></span>`;

/** Panel header: which lap is analysed, and what it is compared with. */
export function cornerControlsHtml(m) {
  if (m.empty) return '';
  const options = m.choices
    .map(
      c =>
        `<option value="${escapeHtml(c.id)}" ${c.id === m.lapId ? 'selected' : ''}>${escapeHtml(c.label)}</option>`,
    )
    .join('');
  return `${sw(m.lapColor)}<select id="corner-lap" class="chip" aria-label="Lap to analyse">${options}</select>
    <span class="hint">vs</span>
    <span class="seg" id="corner-vs" role="group" aria-label="Compare with">
      <button data-vs="ref" class="${m.vs === 'ref' ? 'on' : ''}" ${m.canRef ? '' : 'disabled title="Tick a second lap to compare two laps"'}>${escapeHtml(m.refLabel || 'Reference')}</button><button data-vs="best" class="${m.vs === 'best' ? 'on' : ''}">Best per corner</button>
    </span>`;
}

export function cornerTheoHtml(m) {
  if (m.empty) return '';
  if (m.theoretical == null) return '<span class="hint">Theoretical best needs a clean lap</span>';
  const under = m.bestLapMs
    ? `<span class="hint"> · ${(m.bestLapMs / 1000 - m.theoretical).toFixed(3)} s under your best lap</span>`
    : '';
  return `<span class="hint" title="Your best time in every corner, from any clean lap, added up">Theoretical best</span> <b class="mono">${fmtLapTime(Math.round(m.theoretical * 1000))}</b>${under}`;
}

/** "Where the time goes": every corner, biggest loss first (or least consistent first), with slip tags. */
export function cornerListHtml(m) {
  if (m.empty) return `<div class="none">${escapeHtml(m.empty)}</div>`;
  const rows = m.sorted
    .map(r => {
      const w = r.delta == null ? 0 : Math.min(1, Math.abs(r.delta) / m.top) * 50;
      const bar = `<span class="cbar"><i class="${tone(r.delta)}" style="${r.delta > 0 ? 'left' : 'right'}:50%;width:${w.toFixed(1)}%"></i></span>`;
      const tags =
        (r.lap?.lockup
          ? `<span class="slip lock" title="${escapeHtml(slipTitle(r.lap.lockup, 'lock-up'))}">lock-up</span>`
          : '') +
        (r.lap?.spin
          ? `<span class="slip spin" title="${escapeHtml(slipTitle(r.lap.spin, 'wheelspin'))}">wheelspin</span>`
          : '');
      const typical = r.typical == null ? '—' : fmtDelta(r.typical);
      return `<tr class="corner ${r.straight ? 'straight' : ''} ${r.i === m.selected ? 'sel' : ''}" data-i="${r.i}">
      <td class="cn">${escapeHtml(shortName(r.name))}${tags}</td><td class="cb">${bar}</td>
      <td class="num ${tone(r.delta)}">${r.delta == null ? '—' : fmtDelta(r.delta)}</td><td class="num typ">${typical}</td></tr>`;
    })
    .join('');
  const on = k => (m.sortBy === k ? ' class="on"' : '');
  const vsName = m.vs === 'ref' ? m.cmpLabel : 'best';
  const head =
    `<tr class="hd"><th>Corner</th><th colspan="2" data-sort="loss"${on('loss')} title="Sort by time lost">${escapeHtml(m.lapLabel)} vs ${escapeHtml(vsName)}</th>` +
    `<th data-sort="typical"${on('typical')} title="How far a typical clean lap is from your best here (median minus best). Click: least consistent first">Typical</th></tr>`;
  const note =
    m.kind === 'detected'
      ? '<div class="hint cl-note">No corner names for this track: corners found in your fastest lap.</div>'
      : '';
  return `<div class="cl-scroll"><table class="cl">${head}${rows}</table></div>${note}`;
}

const intOr = v => (v == null ? '—' : String(Math.round(v)));
const kmh = (a, b) => {
  if (a == null || b == null) return '';
  const d = Math.round(b) - Math.round(a);
  return `${d === 0 ? '±' : d > 0 ? '+' : '−'}${Math.abs(d)} km/h`;
};
const shift = (lapAt, cmpAt) => (lapAt == null || cmpAt == null ? '' : fmtShift(lapAt, cmpAt));

/** Every clean lap's time in this corner as a dot on one line: best purple, the analysed lap and the reference in their colours. */
function stripHtml(m, r) {
  const c = r.cons;
  if (!c || c.n < 2) return '';
  const lo = c.times[0].time,
    hi = c.times.at(-1).time,
    span = hi - lo || 1;
  const pos = t => `${(((t - lo) / span) * 100).toFixed(1)}%`;
  const colour = lap =>
    lap === m.lapId
      ? m.lapColor
      : m.vs === 'ref' && lap === m.refId
        ? m.cmpColor
        : lap === c.times[0].lap
          ? BEST_COLOR
          : null;
  const dots = c.times
    .map(t => {
      const col = colour(t.lap);
      const style = `left:${pos(t.time)}${col ? `;background:${col}` : ''}`;
      return `<i class="dot${col ? ' mark' : ''}" style="${style}" title="${escapeHtml(m.datedLabel(t.lap))}: ${t.time.toFixed(3)} s"></i>`;
    })
    .join('');
  return `<div class="cc-cons">
      <div class="hint">Your ${c.n} clean laps here · best ${c.best.toFixed(3)} s · typical ${fmtDelta(c.median - c.best)} s</div>
      <div class="strip">${dots}<b class="med" style="left:${pos(c.median)}" title="typical (median) ${c.median.toFixed(3)} s"></b></div>
      <div class="strip-ax mono"><span>${lo.toFixed(3)}</span><span>${hi.toFixed(3)}</span></div>
    </div>`;
}

/** The selected corner, the two runs side by side; with none selected, the biggest loss and gain. */
export function cornerCardHtml(m) {
  if (m.empty) return '';
  const r = m.rows[m.selected];
  if (!r) {
    const real = sortByLoss(m.rows.filter(x => x.delta != null));
    const line = (x, what) =>
      x && Math.abs(x.delta) >= FLAT_S
        ? `<div class="cc-line"><span class="hint">${what}</span> ${escapeHtml(shortName(x.name))} <span class="mono ${tone(x.delta)}">${fmtDelta(x.delta)} s</span></div>`
        : '';
    const gain = real.at(-1);
    return `<div class="cc-empty"><div class="hint">Click a corner in the list or on the map.</div>${line(real[0], 'Most time lost')}${line(gain?.delta < 0 ? gain : null, 'Most time gained')}</div>`;
  }
  const { lap, cmp } = r;
  const val = (row, k, dec = 0) =>
    row?.[k] == null ? '—' : dec ? row[k].toFixed(dec) : intOr(row[k]);
  const tr = (label, k, diff, dec) =>
    `<tr><td class="k">${label}</td><td class="num">${val(cmp, k, dec)}</td><td class="num">${val(lap, k, dec)}</td><td class="d">${diff}</td></tr>`;
  const vsWhat = m.vs === 'ref' ? escapeHtml(m.cmpLabel) : 'your best here';
  const slipCell = (row, k, what) => {
    const ev = row?.[k];
    const cls = ev ? ' slipv' : ev === null ? ' none' : '';
    const title = ev ? ` title="${escapeHtml(slipTitle(ev, what))}"` : '';
    return `<td class="num${cls}"${title}>${fmtSlip(row && k in row ? ev : undefined)}</td>`;
  };
  const slipRow = (label, k, what) =>
    (lap && k in lap) || (cmp && k in cmp)
      ? `<tr><td class="k">${label}</td>${slipCell(cmp, k, what)}${slipCell(lap, k, what)}<td class="d"></td></tr>`
      : '';
  let setOn = '';
  if (m.vs === 'best' && r.cmpLap) {
    const action =
      r.cmpLap === m.lapId
        ? ''
        : m.ticked.includes(r.cmpLap)
          ? ' <span class="hint">· in the plots</span>'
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
      ${slipRow('Lock-up', 'lockup', 'lock-up')}${slipRow('Wheelspin', 'spin', 'wheelspin')}
    </table>${setOn}${stripHtml(m, r)}`;
}
