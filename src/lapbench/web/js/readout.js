// The "At cursor" readout: one column per plotted lap, big numbers for speed and gear.

import { escapeHtml, fmtDelta, fmtSessionHeader } from './util.js';

const SLIP_MIN_KMH = 10;
const slip = (lap, key, i) => {
  const w = lap.ch[key]?.[i],
    v = lap.ch.speed?.[i];
  return w == null || v == null || v < SLIP_MIN_KMH ? '\u2014' : (w / v).toFixed(2);
};
const slipPair = (lap, a, b, i) => `<span class="sm">${slip(lap, a, i)}/${slip(lap, b, i)}</span>`;
const hasWheels = lap => ['wheel_fl', 'wheel_fr', 'wheel_rl', 'wheel_rr'].some(k => k in lap.ch);

const fmtGear = g => (g < 0 ? 'R' : g === 0 ? 'N' : String(g));

export function fmtCursorX(x, mode) {
  if (mode === 'dist') return `${Math.round(x)} m`;
  const m = Math.floor(x / 60);
  return `${m}:${(x - m * 60).toFixed(1).padStart(4, '0')}`;
}

export function lapLabel(lap, withDate) {
  return withDate
    ? `Lap ${lap.lap_number} · ${fmtSessionHeader(lap.session_started).split(' · ')[0]}`
    : `Lap ${lap.lap_number}`;
}

/** plotted: from plots.laps(); idx: {lapId: sample index} or null when there is no cursor. */
export function readoutHtml(plotted, idx) {
  if (!plotted.length) return '<span class="none">Tick a lap to read its values.</span>';
  if (!idx) return '<span class="none">Hover the plots or the map to read exact values.</span>';
  const multi = new Set(plotted.map(l => l.meta.session_id)).size > 1;
  const cell = (l, html) => `<span class="v">${html}</span>`;
  const has = k => plotted.some(l => k in l.ch);
  const row = (label, fn, k) =>
    k && !has(k)
      ? ''
      : `<span class="k">${label}</span>` +
        plotted.map(l => cell(l, k && !(k in l.ch) ? '—' : fn(l, idx[l.id]))).join('');
  const num = (v, unit, big) =>
    `<span class="${big ? 'big' : ''}">${v}</span>${unit ? `<span class="u">${unit}</span>` : ''}`;
  return (
    `<span></span>` +
    plotted
      .map(
        l =>
          `<span class="hd"><span class="sw" style="background:${l.color}"></span> ${escapeHtml(lapLabel(l.meta, multi))}</span>`,
      )
      .join('') +
    row('Speed', (l, i) => num(Math.round(l.ch.speed[i]), 'km/h', true), 'speed') +
    row('Gear', (l, i) => num(fmtGear(l.ch.gear[i]), '', true), 'gear') +
    row('Throttle', (l, i) => num(Math.round(l.ch.throttle[i] * 100), '%'), 'throttle') +
    row('Brake', (l, i) => num(Math.round(l.ch.brake[i] * 100), '%'), 'brake') +
    row('Steering', (l, i) => num(Math.round(l.ch.steer[i] * 100), '%'), 'steer') +
    row('RPM', (l, i) => num(Math.round(l.ch.rpm[i]), ''), 'rpm') +
    (plotted.some(hasWheels)
      ? row('Slip front', (l, i) =>
          hasWheels(l) ? slipPair(l, 'wheel_fl', 'wheel_fr', i) : '\u2014',
        ) +
        row('Slip rear', (l, i) =>
          hasWheels(l) ? slipPair(l, 'wheel_rl', 'wheel_rr', i) : '\u2014',
        )
      : '') +
    row('Delta', (l, i) => {
      if (l.isRef) return '<span class="u">ref</span>';
      const d = l.delta ? l.delta[i] : null;
      return d == null
        ? '—'
        : `<span class="${d > 0 ? 'pos' : 'neg'}">${fmtDelta(d)}</span><span class="u">s</span>`;
    })
  );
}

export function renderReadout(els, plotted, idx) {
  const html = readoutHtml(plotted, idx);
  for (const el of els) {
    el.style.setProperty('--cols', Math.max(1, plotted.length));
    el.innerHTML = html;
  }
}
