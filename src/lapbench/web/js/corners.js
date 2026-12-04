// The Corners view: the "where the time goes" list, corner markers for the map and the corner card.
// Pure functions of the app state, so they are tested without a browser.

import { lapLabel } from './readout.js';
import { escapeHtml, fmtDelta, fmtLapTime } from './util.js';

export const BEST_COLOR = '#b7a6ff';
const SAME_M = 3; // brake / throttle points closer than this (m) count as the same
const FLAT_S = 0.02; // gains and losses under this (s) are neither red nor green

// Marker colours by tone(): losing time, gaining time, neither.
const TONE_COLORS = { pos: '#e66767', neg: '#3fbf6f', flat: '#6b7380' };
const WHEEL_NAMES = { FL: 'front-left', FR: 'front-right', RL: 'rear-left', RR: 'rear-right' };

// ---- Choosing the laps ----

/**
 * The lap the view analyses.
 * The chosen one if ticked, else the fastest ticked lap that is not the reference, else the
 * reference.
 */
export function pickCornerLap(laps, ticked, refId, chosen) {
  if (chosen && ticked.includes(chosen)) return chosen;

  const others = laps
    .filter(lap => ticked.includes(lap.id) && lap.id !== refId)
    .sort((a, b) => a.lap_time_ms - b.lap_time_ms);
  const fastest = others[0]?.id;
  if (fastest != null) return fastest;

  return ticked.includes(refId) ? refId : null;
}

/**
 * What the lap is compared with: 'ref' (the reference lap) or 'best' (the best of each corner).
 * Comparing with the reference needs a lap other than the reference.
 */
export function effectiveVs(vs, lapId, refId) {
  const hasOtherLap = lapId && refId && lapId !== refId;
  return vs === 'ref' && hasOtherLap ? 'ref' : 'best';
}

// ---- Rows ----

/** Per corner, every clean lap's time there (fastest first), the best and the median. */
export function consistency(corners, laps) {
  const cleanLaps = laps.filter(lap => lap.valid && !lap.out_lap && !lap.in_lap);
  const clean = new Set(cleanLaps.map(lap => lap.id));

  return corners.corners.map((_, i) => {
    const times = Object.entries(corners.laps)
      .filter(([id, rows]) => clean.has(id) && rows[i]?.time != null)
      .map(([lap, rows]) => ({ lap, time: rows[i].time }))
      .sort((a, b) => a.time - b.time);

    return {
      n: times.length,
      best: times[0]?.time ?? null,
      median: medianTime(times),
      times,
    };
  });
}

/** The median of `times` ([{time}], sorted); null when there are none. */
function medianTime(times) {
  const n = times.length;
  if (!n) return null;

  const mid = n >> 1;
  if (n % 2) return times[mid].time;

  return (times[mid - 1].time + times[mid].time) / 2;
}

/**
 * One row per corner: the lap's metrics, the comparison's, and how they differ.
 * delta = lap time - comparison time (s). typical = how far a typical clean lap is from the best
 * there (median - best; needs 2 clean laps).
 */
export function cornerRows(corners, lapId, vs, refId, cons = []) {
  return corners.corners.map((corner, i) => {
    const lap = corners.laps[lapId]?.[i] ?? null;
    const cmp = (vs === 'ref' ? corners.laps[refId]?.[i] : corners.best[i]) ?? null;
    const bothTimed = lap?.time != null && cmp?.time != null;
    const delta = bothTimed ? lap.time - cmp.time : null;

    const stats = cons[i];
    const typical = stats && stats.n >= 2 ? stats.median - stats.best : null;

    return {
      ...corner,
      i,
      lap,
      cmp,
      cmpLap: vs === 'ref' ? refId : (cmp?.lap ?? null),
      delta,
      typical,
      cons: stats ?? null,
    };
  });
}

/** Biggest loss first; corners without a delta last, in track order. */
export function sortByLoss(rows) {
  return [...rows].sort(biggestFirst('delta'));
}

/** Sort by time lost ('loss') or by the typical gap to your best ('typical'), biggest first. */
export function sortRows(rows, by) {
  if (by !== 'typical') return sortByLoss(rows);

  return [...rows].sort(biggestFirst('typical'));
}

/** A sort comparator: biggest `key` first, rows without one last, ties in track order. */
function biggestFirst(key) {
  return (a, b) => {
    const missingFirst = (a[key] == null) - (b[key] == null);
    if (missingFirst) return missingFirst;

    const smallerFirst = (b[key] ?? 0) - (a[key] ?? 0);
    if (smallerFirst) return smallerFirst;

    return a.i - b.i;
  };
}

// ---- Formatting ----

/** A slip event as "FR 54 %"; null = measured, none; undefined = the lap has no wheel speeds. */
export function fmtSlip(ev) {
  if (ev === undefined) return '—';
  if (ev === null) return 'none';

  return `${ev.wheels} ${ev.slip} %`;
}

/** Tooltip for a slip event, e.g. "front-right lock-up: 54 % slip for 25 m from 733 m". */
function slipTitle(ev, what) {
  const wheels = ev.wheels
    .split(' ')
    .map(w => WHEEL_NAMES[w] || w)
    .join(' + ');
  const metres = Math.round(ev.m);
  const from = Math.round(ev.at);

  return `${wheels} ${what}: ${ev.slip} % slip for ${metres} m from ${from} m`;
}

/**
 * Where the lap brakes (or goes flat out) compared with the comparison.
 * "12 m earlier", "5 m later", "same".
 */
export function fmtShift(lapAt, cmpAt) {
  if (lapAt == null || cmpAt == null) return '—';

  const shift = Math.round(lapAt - cmpAt);
  const metres = Math.abs(shift);
  if (metres < SAME_M) return 'same';

  const direction = shift > 0 ? 'later' : 'earlier';
  return `${metres} m ${direction}`;
}

/** fmtShift, but blank instead of a dash when either point is missing. */
function shiftText(lapAt, cmpAt) {
  if (lapAt == null || cmpAt == null) return '';

  return fmtShift(lapAt, cmpAt);
}

/** Speed gained from a to b, e.g. "+5 km/h", "−3 km/h", "±0 km/h"; blank if either is missing. */
function speedDiffText(a, b) {
  if (a == null || b == null) return '';

  const diff = Math.round(b) - Math.round(a);
  return `${signOf(diff)}${Math.abs(diff)} km/h`;
}

function signOf(diff) {
  if (diff === 0) return '±';
  if (diff > 0) return '+';
  return '−';
}

/** "Village Corner" -> "Village": the name without a trailing Corner or Curve. */
export const shortName = name => name.replace(/\s+(Corner|Curve)$/i, '');

/** CSS class for a time difference: 'pos' = losing time, 'neg' = gaining, 'flat' = neither. */
function tone(delta) {
  if (delta == null || Math.abs(delta) < FLAT_S) return 'flat';

  return delta > 0 ? 'pos' : 'neg';
}

/** The biggest time difference in `rows` (s), at least 0.05: the scale for bars and markers. */
function maxLoss(rows) {
  const losses = rows.map(row => Math.abs(row.delta ?? 0));
  return Math.max(0.05, ...losses);
}

// ---- Map markers ----

/**
 * Map markers for the corners (not straights).
 * Red = the lap loses time here, green = gains, bigger = more. Every corner is named; the biggest
 * gains and losses are `strong` (brighter labels).
 */
export function markers(rows, selected) {
  const top = maxLoss(rows);

  // the 4 biggest gains or losses of at least 0.05 s
  const strongest = rows
    .filter(row => !row.straight && row.delta != null && Math.abs(row.delta) >= 0.05)
    .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))
    .slice(0, 4)
    .map(row => row.i);
  const strong = new Set(strongest);

  const onMap = rows.filter(row => !row.straight && row.x != null && row.z != null);

  return onMap.map(row => {
    const size = Math.min(1, Math.abs(row.delta ?? 0) / top);

    return {
      i: row.i,
      x: row.x,
      z: row.z,
      selected: row.i === selected,
      color: TONE_COLORS[tone(row.delta)],
      r: 4 + 6 * size,
      label: shortName(row.name),
      strong: strong.has(row.i),
    };
  });
}

// ---- The view model ----

/**
 * Everything the list and the card show, from the app state.
 * s: state values; colorOf: lap id -> colour; refId: the reference lap.
 */
export function cornerModel(s, colorOf, refId) {
  const { corners, laps, ticked } = s;
  if (!ticked.length) return { empty: 'Tick a lap to see where it gains and loses time.' };
  if (!corners) return { empty: 'Finding corners…' };
  if (!corners.corners.length) {
    return { empty: 'No corners found: this lap has no real braking zones.' };
  }

  const lapId = pickCornerLap(laps, ticked, refId, s.cornerLap);
  const vs = effectiveVs(s.cornerVs, lapId, refId);
  const rows = cornerRows(corners, lapId, vs, refId, consistency(corners, laps));
  const sortBy = s.cornerSort === 'typical' ? 'typical' : 'loss';

  // laps from more than one session need dates to tell them apart
  const tickedLaps = laps.filter(lap => ticked.includes(lap.id));
  const multiSession = new Set(tickedLaps.map(lap => lap.session_id)).size > 1;

  const meta = id => laps.find(lap => lap.id === id);
  const label = id => (meta(id) ? lapLabel(meta(id), multiSession) : 'lap');
  const datedLabel = id => (meta(id) ? lapLabel(meta(id), true) : id);
  const bestLap = meta(corners.best_lap);

  // the reference cannot be analysed against itself
  const choices = ticked
    .filter(id => vs === 'best' || id !== refId)
    .map(id => ({ id, label: label(id), color: colorOf(id) }));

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
    choices,
    datedLabel,
    ticked,
  };
}

// ---- HTML ----

const swatch = color => `<span class="sw" style="background:${color}"></span>`;

/** Panel header: which lap is analysed, and what it is compared with. */
export function cornerControlsHtml(m) {
  if (m.empty) return '';

  const options = m.choices.map(choice => lapOptionHtml(choice, m.lapId)).join('');
  const selectAttrs = 'id="corner-lap" class="chip" aria-label="Lap to analyse"';
  const lapSelect = `<select ${selectAttrs}>${options}</select>`;

  const refClass = m.vs === 'ref' ? 'on' : '';
  const refDisabled = m.canRef ? '' : 'disabled title="Tick a second lap to compare two laps"';
  const refName = escapeHtml(m.refLabel || 'Reference');
  const refButton = `<button data-vs="ref" class="${refClass}" ${refDisabled}>${refName}</button>`;

  const bestClass = m.vs === 'best' ? 'on' : '';
  const bestButton = `<button data-vs="best" class="${bestClass}">Best per corner</button>`;

  return `${swatch(m.lapColor)}${lapSelect}
    <span class="hint">vs</span>
    <span class="seg" id="corner-vs" role="group" aria-label="Compare with">
      ${refButton}${bestButton}
    </span>`;
}

function lapOptionHtml(choice, selectedId) {
  const selected = choice.id === selectedId ? 'selected' : '';
  const label = escapeHtml(choice.label);

  return `<option value="${escapeHtml(choice.id)}" ${selected}>${label}</option>`;
}

/** The theoretical best lap: your best time in every corner, added up. */
export function cornerTheoHtml(m) {
  if (m.empty) return '';
  if (m.theoretical == null) return '<span class="hint">Theoretical best needs a clean lap</span>';

  const title = 'Your best time in every corner, from any clean lap, added up';
  const label = `<span class="hint" title="${title}">Theoretical best</span>`;
  const time = fmtLapTime(Math.round(m.theoretical * 1000));

  let under = '';
  if (m.bestLapMs) {
    const seconds = (m.bestLapMs / 1000 - m.theoretical).toFixed(3);
    under = `<span class="hint"> · ${seconds} s under your best lap</span>`;
  }

  return `${label} <b class="mono">${time}</b>${under}`;
}

/**
 * "Where the time goes": every corner with slip tags.
 * Biggest loss first, or least consistent first.
 */
export function cornerListHtml(m) {
  if (m.empty) return `<div class="none">${escapeHtml(m.empty)}</div>`;

  const rows = m.sorted.map(row => listRowHtml(row, m)).join('');
  const head = listHeadHtml(m);

  let note = '';
  if (m.kind === 'detected') {
    const text = 'No corner names for this track: corners found in your fastest lap.';
    note = `<div class="hint cl-note">${text}</div>`;
  }

  return `<div class="cl-scroll"><table class="cl">${head}${rows}</table></div>${note}`;
}

/** The list's header row; clicking the delta or the Typical heading sorts by it. */
function listHeadHtml(m) {
  const onIfSortedBy = key => (m.sortBy === key ? ' class="on"' : '');

  const vsName = m.vs === 'ref' ? m.cmpLabel : 'best';
  const lossLabel = `${escapeHtml(m.lapLabel)} vs ${escapeHtml(vsName)}`;
  const lossAttrs = `colspan="2" data-sort="loss"${onIfSortedBy('loss')} title="Sort by time lost"`;
  const loss = `<th ${lossAttrs}>${lossLabel}</th>`;

  const typicalTitle =
    'How far a typical clean lap is from your best here (median minus best). ' +
    'Click: least consistent first';
  const typicalAttrs = `data-sort="typical"${onIfSortedBy('typical')} title="${typicalTitle}"`;
  const typical = `<th ${typicalAttrs}>Typical</th>`;

  return `<tr class="hd"><th>Corner</th>${loss}${typical}</tr>`;
}

/** One corner in the list: name and slip tags, a bar for the time lost or gained, the numbers. */
function listRowHtml(row, m) {
  const rowTone = tone(row.delta);

  // the bar starts at the middle: losses grow to the right, gains to the left
  const barWidth = row.delta == null ? 0 : Math.min(1, Math.abs(row.delta) / m.top) * 50;
  const barSide = row.delta > 0 ? 'left' : 'right';
  const barStyle = `${barSide}:50%;width:${barWidth.toFixed(1)}%`;
  const bar = `<span class="cbar"><i class="${rowTone}" style="${barStyle}"></i></span>`;

  const name = escapeHtml(shortName(row.name));
  const lockupTag = row.lap?.lockup ? slipTagHtml('lock', row.lap.lockup, 'lock-up') : '';
  const spinTag = row.lap?.spin ? slipTagHtml('spin', row.lap.spin, 'wheelspin') : '';

  const delta = row.delta == null ? '—' : fmtDelta(row.delta);
  const typical = row.typical == null ? '—' : fmtDelta(row.typical);

  const straightClass = row.straight ? 'straight' : '';
  const selectedClass = row.i === m.selected ? 'sel' : '';

  return `<tr class="corner ${straightClass} ${selectedClass}" data-i="${row.i}">
      <td class="cn">${name}${lockupTag}${spinTag}</td><td class="cb">${bar}</td>
      <td class="num ${rowTone}">${delta}</td><td class="num typ">${typical}</td></tr>`;
}

/** A "lock-up" or "wheelspin" tag; its tooltip says which wheels slipped, how much and where. */
function slipTagHtml(kind, ev, what) {
  const title = escapeHtml(slipTitle(ev, what));

  return `<span class="slip ${kind}" title="${title}">${what}</span>`;
}

/**
 * The selected corner, the two runs side by side.
 * With none selected, the biggest loss and gain.
 */
export function cornerCardHtml(m) {
  if (m.empty) return '';

  const row = m.rows[m.selected];
  if (!row) return summaryCardHtml(m.rows);

  const header = cardHeaderHtml(m, row);
  const table = cardTableHtml(m, row.lap, row.cmp);
  const bestHere = bestHereHtml(m, row);
  const strip = stripHtml(m, row);

  return `${header}
    ${table}${bestHere}${strip}`;
}

/** The card with no corner selected: where the lap lost and gained the most. */
function summaryCardHtml(rows) {
  const byLoss = sortByLoss(rows.filter(row => row.delta != null));
  const biggestLoss = byLoss[0];
  const last = byLoss.at(-1);
  const biggestGain = last?.delta < 0 ? last : null;

  const hint = '<div class="hint">Click a corner in the list or on the map.</div>';
  const lostLine = summaryLineHtml(biggestLoss, 'Most time lost');
  const gainedLine = summaryLineHtml(biggestGain, 'Most time gained');

  return `<div class="cc-empty">${hint}${lostLine}${gainedLine}</div>`;
}

/** "Most time lost Village +0.400 s"; blank without a corner or when the difference is tiny. */
function summaryLineHtml(row, what) {
  if (!row || Math.abs(row.delta) < FLAT_S) return '';

  const name = escapeHtml(shortName(row.name));
  const delta = `<span class="mono ${tone(row.delta)}">${fmtDelta(row.delta)} s</span>`;

  return `<div class="cc-line"><span class="hint">${what}</span> ${name} ${delta}</div>`;
}

/** The card's heading: corner, what it is compared with, where it is, and the time difference. */
function cardHeaderHtml(m, row) {
  const name = `<div class="cc-name">${escapeHtml(row.name)}</div>`;

  const vsWhat = m.vs === 'ref' ? escapeHtml(m.cmpLabel) : 'your best here';
  const where = `${Math.round(row.start)}–${Math.round(row.end)} m`;
  const subtitle = `<div class="hint">${escapeHtml(m.lapLabel)} vs ${vsWhat} · ${where}</div>`;

  const delta = row.delta == null ? '—' : `${fmtDelta(row.delta)} s`;

  return `<div class="cc-h">
      <div>${name}${subtitle}</div>
      <div class="cc-delta mono ${tone(row.delta)}">${delta}</div>
    </div>`;
}

/** The card's table: the comparison's and the lap's metrics side by side, and how they differ. */
function cardTableHtml(m, lap, cmp) {
  function metricRow(label, key, diff, decimals) {
    const cmpValue = metricText(cmp, key, decimals);
    const lapValue = metricText(lap, key, decimals);
    const values = `<td class="num">${cmpValue}</td><td class="num">${lapValue}</td>`;

    return `<tr><td class="k">${label}</td>${values}<td class="d">${diff}</td></tr>`;
  }

  // only when one of the two laps has wheel speeds
  function slipRow(label, key, what) {
    const measured = (lap && key in lap) || (cmp && key in cmp);
    if (!measured) return '';

    const values = slipCellHtml(cmp, key, what) + slipCellHtml(lap, key, what);
    return `<tr><td class="k">${label}</td>${values}<td class="d"></td></tr>`;
  }

  const cmpHeading = `<th>${swatch(m.cmpColor)}${escapeHtml(m.cmpLabel)}</th>`;
  const lapHeading = `<th>${swatch(m.lapColor)}${escapeHtml(m.lapLabel)}</th>`;
  const headings = `<tr class="hd"><th></th>${cmpHeading}${lapHeading}<th></th></tr>`;

  const time = metricRow('Time (s)', 'time', '', 3);
  const entry = metricRow('Entry speed', 'entry', speedDiffText(cmp?.entry, lap?.entry));
  const slowest = metricRow('Slowest', 'min', speedDiffText(cmp?.min, lap?.min));
  const exit = metricRow('Exit speed', 'exit', speedDiffText(cmp?.exit, lap?.exit));
  const braking = metricRow('Braking at (m)', 'brake_at', shiftText(lap?.brake_at, cmp?.brake_at));
  const throttleShift = shiftText(lap?.full_at, cmp?.full_at);
  const fullThrottle = metricRow('Full throttle at (m)', 'full_at', throttleShift);
  const lockup = slipRow('Lock-up', 'lockup', 'lock-up');
  const spin = slipRow('Wheelspin', 'spin', 'wheelspin');

  return `<table class="cc-t">
      ${headings}
      ${time}
      ${entry}
      ${slowest}
      ${exit}
      ${braking}
      ${fullThrottle}
      ${lockup}${spin}
    </table>`;
}

/** A metric of the card's table: whole numbers unless `decimals` says otherwise. */
function metricText(row, key, decimals = 0) {
  const value = row?.[key];
  if (value == null) return '—';
  if (decimals) return value.toFixed(decimals);

  return String(Math.round(value));
}

/** A slip cell of the card: "FR 54 %", "none", or a dash when the lap has no wheel speeds. */
function slipCellHtml(row, key, what) {
  const ev = row?.[key];

  let cls = '';
  let title = '';
  if (ev) {
    cls = ' slipv';
    title = ` title="${escapeHtml(slipTitle(ev, what))}"`;
  } else if (ev === null) {
    cls = ' none';
  }

  const measured = row && key in row;
  const text = fmtSlip(measured ? ev : undefined);

  return `<td class="num${cls}"${title}>${text}</td>`;
}

/** Comparing with the best per corner: the lap that set this one, and a button to plot it. */
function bestHereHtml(m, row) {
  if (m.vs !== 'best' || !row.cmpLap) return '';

  const lapName = escapeHtml(m.datedLabel(row.cmpLap));
  const thisLap = row.cmpLap === m.lapId ? ' <span class="hint">(this lap)</span>' : '';
  const action = bestLapActionHtml(m, row.cmpLap);

  const label = '<span class="hint">Best here:</span>';
  return `<div class="cc-set">${label} ${lapName}${thisLap}${action}</div>`;
}

/**
 * What can be done with the lap that set the corner's best.
 * Nothing if it is the analysed lap; "in the plots" if it is ticked; else a button to tick it.
 */
function bestLapActionHtml(m, lapId) {
  if (lapId === m.lapId) return '';
  if (m.ticked.includes(lapId)) return ' <span class="hint">· in the plots</span>';

  const disabled = m.ticked.length >= 4 ? 'disabled title="Compare up to 4 laps"' : '';
  return ` <button class="btn" data-tick="${escapeHtml(lapId)}" ${disabled}>Show in plots</button>`;
}

/**
 * Every clean lap's time in this corner as a dot on one line.
 * The best is purple, the analysed lap and the reference in their colours.
 */
function stripHtml(m, row) {
  const stats = row.cons;
  if (!stats || stats.n < 2) return '';

  const fastest = stats.times[0];
  const lo = fastest.time;
  const hi = stats.times.at(-1).time;
  const span = hi - lo || 1;
  const position = time => `${(((time - lo) / span) * 100).toFixed(1)}%`;

  function dotColour(lap) {
    if (lap === m.lapId) return m.lapColor;
    if (m.vs === 'ref' && lap === m.refId) return m.cmpColor;
    if (lap === fastest.lap) return BEST_COLOR;
    return null;
  }

  function dotHtml({ lap, time }) {
    const colour = dotColour(lap);
    const markClass = colour ? ' mark' : '';
    const background = colour ? `;background:${colour}` : '';
    const style = `left:${position(time)}${background}`;
    const title = `${escapeHtml(m.datedLabel(lap))}: ${time.toFixed(3)} s`;

    return `<i class="dot${markClass}" style="${style}" title="${title}"></i>`;
  }

  const dots = stats.times.map(dotHtml).join('');

  const best = stats.best.toFixed(3);
  const typical = fmtDelta(stats.median - stats.best);
  const summary = `Your ${stats.n} clean laps here · best ${best} s · typical ${typical} s`;

  const medianTitle = `typical (median) ${stats.median.toFixed(3)} s`;
  const medianStyle = `left:${position(stats.median)}`;
  const median = `<b class="med" style="${medianStyle}" title="${medianTitle}"></b>`;

  return `<div class="cc-cons">
      <div class="hint">${summary}</div>
      <div class="strip">${dots}${median}</div>
      <div class="strip-ax mono"><span>${lo.toFixed(3)}</span><span>${hi.toFixed(3)}</span></div>
    </div>`;
}
