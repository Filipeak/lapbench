// Stacked uPlot charts with one shared cursor and one shared x zoom.

import { pickReference } from './lapsPanel.js';
import { bsearchNearest, escapeHtml, fmtClock, fmtDelta } from './util.js';

export const CHANNEL_SPECS = [
  { k: 'delta', name: 'Delta', unit: 's', h: 90 },
  { k: 'speed', name: 'Speed', unit: 'km/h', h: 150 },
  { k: 'throttle', name: 'Throttle', unit: '%', h: 90, range: [0, 105], scale: 100 },
  { k: 'brake', name: 'Brake', unit: '%', h: 90, range: [0, 105], scale: 100 },
  { k: 'steer', name: 'Steering', unit: '%', h: 100, sym: true, scale: 100 },
  { k: 'gear', name: 'Gear', unit: '', h: 80, step: true },
  { k: 'rpm', name: 'RPM', unit: '', h: 90 },
];
const AXIS = {
  stroke: '#6b7380', font: '11px "Geist Mono", ui-monospace, monospace',
  grid: { stroke: 'rgba(255,255,255,0.055)', width: 1 }, ticks: { stroke: 'rgba(255,255,255,0.08)', width: 1, size: 4 },
};
const X_AXIS_H = 26;

export const fmtGear = g => (g == null ? '—' : g < 0 ? 'R' : g === 0 ? 'N' : String(g));
export const gearSplits = (min, max) => {
  const out = [];
  for (let g = Math.ceil(min); g <= Math.floor(max); g++) out.push(g);
  return out;
};

/** y range for a channel; `arrays` hold values already multiplied by spec.scale. */
export function yRange(spec, arrays) {
  if (spec.range) return spec.range;
  let lo = Infinity, hi = -Infinity;
  for (const arr of arrays) for (const v of arr) if (v != null) { if (v < lo) lo = v; if (v > hi) hi = v; }
  if (spec.k === 'delta' || spec.sym) {
    const m = Number.isFinite(lo) ? Math.max(Math.abs(lo), Math.abs(hi)) * 1.15 : 0;
    return m > 0 ? [-m, m] : [-1, 1];
  }
  if (!Number.isFinite(lo)) return [0, 1];
  if (spec.step) return [lo - 0.5, hi + 0.5];
  const pad = (hi - lo) * 0.08 || 1;
  return [lo - pad, hi + pad];
}

/**
 * [[xs, ys], ...] -> [mergedXs, ys1, ys2, ...]. Where a series has no sample at a merged x the value is
 * `undefined` (uPlot skips undefined when snapping each series' hover dot; null would be a real gap).
 */
export function alignSeries(series) {
  if (series.length === 1) return [series[0][0], series[0][1]];
  const xs = [...new Set(series.flatMap(([x]) => x))].sort((a, b) => a - b);
  const at = new Map(xs.map((x, i) => [x, i]));
  return [xs, ...series.map(([x, y]) => {
    const out = new Array(xs.length).fill(undefined);
    x.forEach((xv, i) => { out[at.get(xv)] = y[i]; });
    return out;
  })];
}

const hasChannel = (lap, spec) => spec.k in lap.ch;

/** The charts to draw: delta always, every other channel only if some plotted lap has it. */
export function availableSpecs(plotted) {
  return CHANNEL_SPECS.filter(spec => spec.k === 'delta' || plotted.some(l => hasChannel(l, spec)));
}

const fmtValue = (spec, v) => {
  if (v == null) return '—';
  if (spec.k === 'delta') return fmtDelta(v);
  if (spec.k === 'gear') return fmtGear(v);
  return String(Math.round(v));
};

/** Laps that are ticked and loaded, in tick order, with their colour and x array for the mode. */
export function plottedLaps(state, colors) {
  const { laps, ticked, lapData, mode, refId } = state.get();
  const ref = pickReference(laps, ticked, refId);
  return ticked.filter(id => lapData[id]).map(id => {
    const data = lapData[id];
    return { id, meta: laps.find(l => l.id === id), color: colors.colorOf(id), isRef: id === ref,
             ch: data.channels, delta: data.delta, xs: mode === 'dist' ? data.channels.dist : data.channels.time };
  });
}

export function createPlots(el, state, colors, { onCursor, onRange } = {}) {
  let charts = [], heads = [], plotted = [], syncing = false, full = [0, 1];

  function header(spec, refName) {
    const unit = spec.k === 'delta' ? `s vs ${refName}` : spec.unit;
    return `<div class="ph"><span class="n">${spec.name}</span><span class="unit">${escapeHtml(unit)}</span><span class="vals"></span></div>`;
  }

  function seriesFor(spec) {
    const laps = spec.k === 'delta' ? plotted.filter(l => !l.isRef && l.delta) : plotted.filter(l => hasChannel(l, spec));
    const scale = spec.scale || 1;
    const ys = laps.map(l => (spec.k === 'delta' ? l.delta : l.ch[spec.k]).map(v => (v == null ? null : v * scale)));
    return { laps, ys };
  }

  function destroy() {
    charts.forEach(c => c.destroy());
    charts = []; heads = [];
    el.innerHTML = '';
  }

  function rebuild() {
    destroy();
    plotted = plottedLaps(state, colors);
    if (!plotted.length) {
      el.innerHTML = '<div class="none">Tick a lap to see its telemetry.</div>';
      return;
    }
    const mode = state.get().mode;
    full = [0, Math.max(...plotted.map(l => l.xs[l.xs.length - 1]))];
    const ref = plotted.find(l => l.isRef);
    const sync = uPlot.sync(`plots-${mode}`);
    const width = el.clientWidth;
    const specs = availableSpecs(plotted);
    specs.forEach((spec, ci) => {
      const last = ci === specs.length - 1;
      const box = document.createElement('div');
      box.className = 'p';
      box.innerHTML = header(spec, ref ? `Lap ${ref.meta.lap_number}` : 'reference');
      el.appendChild(box);
      const { laps, ys } = seriesFor(spec);
      heads.push({ spec, laps, vals: box.querySelector('.vals') });
      const data = laps.length ? alignSeries(laps.map((l, i) => [l.xs, ys[i]])) : [[0, full[1]]];
      const range = yRange(spec, ys);
      const yAxis = { ...AXIS, size: 52, values: (u, vals) => vals.map(v => (spec.k === 'delta' ? v.toFixed(1) : spec.k === 'gear' ? fmtGear(v) : String(Math.round(v)))) };
      if (spec.step) yAxis.splits = (u, i, min, max) => gearSplits(min, max);
      const opts = {
        width, height: spec.h + (last ? X_AXIS_H : 0),
        legend: { show: false },
        padding: [6, 10, last ? 0 : 4, 0],
        cursor: { sync: { key: sync.key, setSeries: false }, drag: { x: true, y: false, setScale: true },
                  points: { size: 7, width: 2, stroke: '#0c0d10' } },
        scales: { x: { time: false, range: (u, min, max) => [min ?? full[0], max ?? full[1]] }, y: { range: () => range } },
        axes: [
          { ...AXIS, size: last ? X_AXIS_H : 0, ticks: { ...AXIS.ticks, show: last },
            values: (u, vals) => vals.map(v => (!last ? '' : mode === 'dist' ? `${(v / 1000).toFixed(1)} km` : fmtClock(v))) },
          yAxis,
        ],
        series: [{}, ...laps.map(l => ({ stroke: l.color, width: 1.5, points: { show: false }, spanGaps: true,
                                         ...(spec.step ? { paths: uPlot.paths.stepped({ align: 1 }) } : {}) }))],
        hooks: {
          setCursor: [u => {
            if (u.cursor.left == null || u.cursor.left < 0) return;
            const x = u.posToVal(u.cursor.left, 'x');
            if (u === charts[0] || !charts[0]) { showValues(x); onCursor?.(x); }
          }],
          setScale: [(u, key) => {
            if (key !== 'x' || syncing) return;
            syncing = true;
            const { min, max } = u.scales.x;
            charts.forEach(o => { if (o !== u) o.setScale('x', { min, max }); });
            syncing = false;
            onRange?.(min, max, full);
          }],
        },
      };
      if (spec.k === 'delta') opts.hooks.drawAxes = [u => zeroLine(u)];
      charts.push(new uPlot(opts, data, box));
    });
  }

  function zeroLine(u) {
    const y = u.valToPos(0, 'y', true);
    const { ctx, bbox } = u;
    ctx.save();
    ctx.strokeStyle = 'rgba(255,255,255,0.22)';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(bbox.left, y); ctx.lineTo(bbox.left + bbox.width, y); ctx.stroke();
    ctx.restore();
  }

  function showValues(x) {
    for (const h of heads) {
      if (!h.laps.length) { h.vals.innerHTML = h.spec.k === 'delta' ? '<span class="unit">tick another lap to compare</span>' : ''; continue; }
      h.vals.innerHTML = h.laps.map(l => {
        const i = bsearchNearest(l.xs, x);
        const raw = h.spec.k === 'delta' ? l.delta[i] : l.ch[h.spec.k][i];
        const v = raw == null ? null : raw * (h.spec.scale || 1);
        const cls = h.spec.k === 'delta' && v != null ? (v > 0 ? 'pos' : 'neg') : '';
        return `<span><i style="background:${l.color}"></i><span class="mono ${cls}">${fmtValue(h.spec, v)}</span></span>`;
      }).join('');
    }
  }

  return {
    rebuild,
    destroy,
    showValues,
    setCursorX(x) {
      const u = charts[0];
      if (!u) return;
      u.setCursor({ left: u.valToPos(x, 'x'), top: 10 });
    },
    resetZoom() { charts.forEach(c => c.setScale('x', { min: full[0], max: full[1] })); },
    resize() { charts.forEach(c => c.setSize({ width: el.clientWidth, height: c.height })); },
    laps: () => plotted,
  };
}
