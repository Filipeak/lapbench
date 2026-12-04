// Stacked uPlot charts with one shared cursor and one shared x zoom.

import { hasG } from './ggCircle.js';
import { pickReference } from './lapsPanel.js';
import { lapLabel } from './readout.js';
import { bsearchNearest, escapeHtml, fmtDelta } from './util.js';

export const CHANNEL_SPECS = [
  { k: 'delta', name: 'Delta', unit: 's', h: 90 },
  { k: 'speed', name: 'Speed', unit: 'km/h', h: 150 },
  { k: 'throttle', name: 'Throttle', unit: '%', h: 90, range: [0, 105], scale: 100 },
  { k: 'brake', name: 'Brake', unit: '%', h: 90, range: [0, 105], scale: 100 },
  {
    k: 'slip',
    name: 'Wheel slip',
    unit: 'wheel \u00f7 car speed',
    h: 110,
    range: [0, 1.5],
    wheels: true,
  },
  { k: 'steer', name: 'Steering', unit: '%', h: 100, sym: true, scale: 100 },
  { k: 'gear', name: 'Gear', unit: '', h: 80, step: true },
  { k: 'rpm', name: 'RPM', unit: '', h: 90 },
];
const AXIS = {
  stroke: '#6b7380',
  font: '11px "Geist Mono", ui-monospace, monospace',
  grid: { stroke: 'rgba(255,255,255,0.055)', width: 1 },
  ticks: { stroke: 'rgba(255,255,255,0.08)', width: 1, size: 4 },
};
const X_AXIS_H = 26;
const SLIP_MIN_KMH = 10;

// left wheels violet, right wheels pink (apart from the lap colours); rears dashed
export const WHEEL_STYLES = [
  { k: 'wheel_fl', label: 'FL', stroke: '#9085e9' },
  { k: 'wheel_fr', label: 'FR', stroke: '#d55181' },
  { k: 'wheel_rl', label: 'RL', stroke: '#9085e9', dash: [5, 4] },
  { k: 'wheel_rr', label: 'RR', stroke: '#d55181', dash: [5, 4] },
];

/** Wheel speed / car speed per sample; null where the car is slower than `minKmh` or data is missing. */
export function slipRatio(wheel, speed, minKmh = SLIP_MIN_KMH) {
  return wheel.map((w, i) =>
    w == null || speed[i] == null || speed[i] < minKmh ? null : w / speed[i],
  );
}

export const slipAt = (lap, key, i) => {
  const w = lap.ch[key]?.[i],
    v = lap.ch.speed[i];
  return w == null || v == null || v < SLIP_MIN_KMH ? null : w / v;
};

const hasWheels = lap => WHEEL_STYLES.some(w => w.k in lap.ch);

/** Lap whose wheels the slip chart shows: the chosen one, else the reference, else any lap with wheels. */
export function pickWheelLap(plotted, chosenId) {
  const withWheels = plotted.filter(hasWheels);
  return (
    (
      withWheels.find(l => l.id === chosenId) ||
      withWheels.find(l => l.isRef) ||
      withWheels[0] ||
      {}
    ).id ?? null
  );
}

export const fmtGear = g => (g == null ? '—' : g < 0 ? 'R' : g === 0 ? 'N' : String(g));
// fewest decimals (0-3) that write x exactly, e.g. 0.25 -> 2
const decimalsFor = x =>
  [0, 1, 2, 3].find(d => Math.abs(x * 10 ** d - Math.round(x * 10 ** d)) < 1e-6) ?? 3;

/** x-axis tick labels: as many decimals as the tick spacing `incr` needs, so ticks never repeat or round. */
export function axisLabels(vals, incr, mode) {
  if (mode === 'dist') {
    const d = decimalsFor(incr / 1000);
    return vals.map(v => `${(v / 1000).toFixed(d)} km`);
  }
  const d = decimalsFor(incr);
  return vals.map(v => {
    const r = Number(v.toFixed(d)),
      m = Math.floor(r / 60),
      s = r - m * 60; // round first: 119.99999 -> 2:00
    return `${m}:${s.toFixed(d).padStart(d ? 3 + d : 2, '0')}`;
  });
}

/** Gear ticks; with room for fewer than every gear, every 2nd (3rd, ...) gear counted from N. */
export const gearSplits = (min, max, maxTicks = Infinity) => {
  const lo = Math.ceil(min),
    hi = Math.floor(max);
  const step = Math.max(1, Math.ceil((hi - lo + 1) / maxTicks));
  const out = [];
  for (let g = lo; g <= hi; g++) if (step === 1 || g % step === 0) out.push(g);
  return out;
};

/** y range for a channel; `arrays` hold values already multiplied by spec.scale. */
export function yRange(spec, arrays) {
  if (spec.range) return spec.range;
  let lo = Infinity,
    hi = -Infinity;
  for (const arr of arrays)
    for (const v of arr)
      if (v != null) {
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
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
  return [
    xs,
    ...series.map(([x, y]) => {
      const out = new Array(xs.length).fill(undefined);
      x.forEach((xv, i) => {
        out[at.get(xv)] = y[i];
      });
      return out;
    }),
  ];
}

const hasChannel = (lap, spec) => (spec.wheels ? hasWheels(lap) : spec.k in lap.ch);

/** The charts to draw: delta always, every other channel only if some plotted lap has it. */
export function availableSpecs(plotted) {
  return CHANNEL_SPECS.filter(spec => spec.k === 'delta' || plotted.some(l => hasChannel(l, spec)));
}

/** The charts drawn: the available ones the user has not hidden (hidden: list of spec keys). */
export const visibleSpecs = (plotted, hidden) =>
  availableSpecs(plotted).filter(spec => !hidden.includes(spec.k));

/** The hidden list after pressing All (show every chart) or None (hide every chart in `toggles`). */
export const hiddenFor = (choice, toggles) => (choice === 'none' ? toggles.map(t => t.k) : []);

/** One show / hide chip per available chart, plus the G-G circle when a lap has G data. */
export function plotToggles(plotted) {
  if (!plotted.length) return [];
  return [
    ...availableSpecs(plotted).map(s => ({ k: s.k, name: s.name })),
    ...(plotted.some(hasG) ? [{ k: 'gg', name: 'G-G' }] : []),
  ];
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
  return ticked
    .filter(id => lapData[id])
    .map(id => {
      const data = lapData[id];
      return {
        id,
        meta: laps.find(l => l.id === id),
        color: colors.colorOf(id),
        isRef: id === ref,
        ch: data.channels,
        delta: data.delta,
        xs: mode === 'dist' ? data.channels.dist : data.channels.time,
      };
    });
}

export function createPlots(el, state, colors, { onCursor, onRange } = {}) {
  let charts = [],
    heads = [],
    plotted = [],
    syncing = false,
    full = [0, 1];

  function header(spec, refName, picker = '') {
    const unit = spec.k === 'delta' ? `s vs ${refName}` : spec.unit;
    return `<div class="ph"><span class="n">${spec.name}</span><span class="unit">${escapeHtml(unit)}</span>${picker}<span class="vals"></span></div>`;
  }

  function wheelPicker(wheelLap) {
    const options = plotted.filter(hasWheels);
    if (options.length < 2)
      return `<span class="unit">${escapeHtml(lapLabel(wheelLap.meta, false))}</span>`;
    const multi = new Set(options.map(l => l.meta.session_id)).size > 1;
    return `<select class="wheel-pick" aria-label="Lap shown in wheel slip">${options
      .map(
        l =>
          `<option value="${escapeHtml(l.id)}" ${l.id === wheelLap.id ? 'selected' : ''}>${escapeHtml(lapLabel(l.meta, multi))}</option>`,
      )
      .join('')}</select>`;
  }

  function seriesFor(spec) {
    const laps =
      spec.k === 'delta'
        ? plotted.filter(l => !l.isRef && l.delta)
        : plotted.filter(l => hasChannel(l, spec));
    const scale = spec.scale || 1;
    const ys = laps.map(l =>
      (spec.k === 'delta' ? l.delta : l.ch[spec.k]).map(v => (v == null ? null : v * scale)),
    );
    return { laps, ys };
  }

  function destroy() {
    charts.forEach(c => c.destroy());
    charts = [];
    heads = [];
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
    const specs = visibleSpecs(plotted, state.get().hiddenPlots || []);
    if (!specs.length) {
      el.innerHTML = '<div class="none">Every chart is hidden: switch some back on above.</div>';
      return;
    }
    const wheelLap = plotted.find(l => l.id === pickWheelLap(plotted, state.get().wheelLap));
    specs.forEach((spec, ci) => {
      const last = ci === specs.length - 1;
      const box = document.createElement('div');
      box.className = 'p';
      box.innerHTML = header(
        spec,
        ref ? `Lap ${ref.meta.lap_number}` : 'reference',
        spec.wheels ? wheelPicker(wheelLap) : '',
      );
      el.appendChild(box);
      box
        .querySelector('.wheel-pick')
        ?.addEventListener('change', e => state.set({ wheelLap: e.target.value }));
      const wheelSeries = spec.wheels ? WHEEL_STYLES.filter(w => w.k in wheelLap.ch) : null;
      const { laps, ys } = spec.wheels
        ? {
            laps: [wheelLap],
            ys: wheelSeries.map(w => slipRatio(wheelLap.ch[w.k], wheelLap.ch.speed)),
          }
        : seriesFor(spec);
      heads.push({ spec, laps, wheels: wheelSeries, vals: box.querySelector('.vals') });
      const data = spec.wheels
        ? [wheelLap.xs, ...ys]
        : laps.length
          ? alignSeries(laps.map((l, i) => [l.xs, ys[i]]))
          : [[0, full[1]]];
      const range = yRange(spec, ys);
      const yAxis = {
        ...AXIS,
        size: 52,
        values: (u, vals) =>
          vals.map(v =>
            spec.k === 'delta' || spec.wheels
              ? v.toFixed(1)
              : spec.k === 'gear'
                ? fmtGear(v)
                : String(Math.round(v)),
          ),
      };
      if (spec.step)
        yAxis.splits = (u, i, min, max) =>
          gearSplits(min, max, Math.max(2, Math.floor(u.bbox.height / devicePixelRatio / 16)));
      const opts = {
        width,
        height: spec.h + (last ? X_AXIS_H : 0),
        legend: { show: false },
        padding: [6, 10, last ? 0 : 4, 0],
        cursor: {
          sync: { key: sync.key, setSeries: false },
          drag: { x: true, y: false, setScale: true },
          points: { size: 7, width: 2, stroke: '#0c0d10' },
        },
        scales: {
          x: { time: false, range: (u, min, max) => [min ?? full[0], max ?? full[1]] },
          y: { range: () => range },
        },
        axes: [
          {
            ...AXIS,
            size: last ? X_AXIS_H : 0,
            ticks: { ...AXIS.ticks, show: last },
            space: mode === 'dist' ? 80 : 60,
            values: (u, vals, axis, space, incr) =>
              last ? axisLabels(vals, incr, mode) : vals.map(() => ''),
          },
          yAxis,
        ],
        series: [
          {},
          ...(spec.wheels
            ? wheelSeries.map(w => ({
                stroke: w.stroke,
                width: 1.5,
                points: { show: false },
                ...(w.dash ? { dash: w.dash } : {}),
              }))
            : laps.map(l => ({
                stroke: l.color,
                width: 1.5,
                points: { show: false },
                spanGaps: true,
                ...(spec.step ? { paths: uPlot.paths.stepped({ align: 1 }) } : {}),
              }))),
        ],
        hooks: {
          setCursor: [
            u => {
              if (u.cursor.left == null || u.cursor.left < 0) return;
              const x = u.posToVal(u.cursor.left, 'x');
              if (u === charts[0] || !charts[0]) {
                showValues(x);
                onCursor?.(x);
              }
            },
          ],
          setScale: [
            (u, key) => {
              if (key !== 'x' || syncing) return;
              syncing = true;
              const { min, max } = u.scales.x;
              charts.forEach(o => {
                if (o !== u) o.setScale('x', { min, max });
              });
              syncing = false;
              onRange?.(min, max, full);
            },
          ],
        },
      };
      if (spec.k === 'delta') opts.hooks.drawAxes = [u => refLine(u, 0)];
      if (spec.wheels) opts.hooks.drawAxes = [u => refLine(u, 1)];
      charts.push(new uPlot(opts, data, box));
    });
  }

  function refLine(u, value) {
    const y = u.valToPos(value, 'y', true);
    const { ctx, bbox } = u;
    ctx.save();
    ctx.strokeStyle = 'rgba(255,255,255,0.22)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(bbox.left, y);
    ctx.lineTo(bbox.left + bbox.width, y);
    ctx.stroke();
    ctx.restore();
  }

  function showValues(x) {
    for (const h of heads) {
      if (!h.laps.length) {
        h.vals.innerHTML =
          h.spec.k === 'delta' ? '<span class="unit">tick another lap to compare</span>' : '';
        continue;
      }
      if (h.wheels) {
        const l = h.laps[0],
          i = bsearchNearest(l.xs, x);
        h.vals.innerHTML = h.wheels
          .map(w => {
            const r = slipAt(l, w.k, i);
            return `<span><i class="${w.dash ? 'dash' : ''}" style="--c:${w.stroke}"></i>${w.label} <span class="mono">${r == null ? '\u2014' : r.toFixed(2)}</span></span>`;
          })
          .join('');
        continue;
      }
      h.vals.innerHTML = h.laps
        .map(l => {
          const i = bsearchNearest(l.xs, x);
          const raw = h.spec.k === 'delta' ? l.delta[i] : l.ch[h.spec.k][i];
          const v = raw == null ? null : raw * (h.spec.scale || 1);
          const cls = h.spec.k === 'delta' && v != null ? (v > 0 ? 'pos' : 'neg') : '';
          return `<span><i style="background:${l.color}"></i><span class="mono ${cls}">${fmtValue(h.spec, v)}</span></span>`;
        })
        .join('');
    }
  }

  return {
    rebuild,
    destroy,
    showValues,
    setCursorX(x) {
      const u = charts[0];
      if (!u) return;
      // setCursor(opts, fireHooks, publish): without publish = true uPlot moves only this chart, not the synced ones
      u.setCursor({ left: u.valToPos(x, 'x'), top: 10 }, true, true);
    },
    resetZoom() {
      charts.forEach(c => c.setScale('x', { min: full[0], max: full[1] }));
    },
    /** Zoom every chart to [lo, hi] (the setScale hook syncs the rest and reports the range). */
    setRange(lo, hi) {
      charts[0]?.setScale('x', { min: Math.max(full[0], lo), max: Math.min(full[1], hi) });
    },
    resize() {
      charts.forEach(c => c.setSize({ width: el.clientWidth, height: c.height }));
    },
    laps: () => plotted,
  };
}
