// Stacked uPlot charts with one shared cursor and one shared x zoom.

import { hasG } from './ggCircle.js';
import { pickReference } from './lapsPanel.js';
import { lapLabel } from './readout.js';
import { bsearchNearest, escapeHtml, fmtDelta } from './util.js';

// One chart per channel, top to bottom. k: channel key; h: chart height (px); range: fixed y range;
// scale: multiplier for the values (0..1 -> %); sym: y range symmetric around 0; step: drawn as
// steps (gears); wheels: the wheel slip chart, one line per wheel of one lap.
export const CHANNEL_SPECS = [
  { k: 'delta', name: 'Delta', unit: 's', h: 90 },
  { k: 'speed', name: 'Speed', unit: 'km/h', h: 150 },
  { k: 'throttle', name: 'Throttle', unit: '%', h: 90, range: [0, 105], scale: 100 },
  { k: 'brake', name: 'Brake', unit: '%', h: 90, range: [0, 105], scale: 100 },
  {
    k: 'slip',
    name: 'Wheel slip',
    unit: 'wheel ÷ car speed',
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
const X_AXIS_H = 26; // px: the x axis under the bottom chart
const SLIP_MIN_KMH = 10; // slower than this, wheel slip is not shown

// Left wheels violet, right wheels pink (apart from the lap colours); rears dashed.
export const WHEEL_STYLES = [
  { k: 'wheel_fl', label: 'FL', stroke: '#9085e9' },
  { k: 'wheel_fr', label: 'FR', stroke: '#d55181' },
  { k: 'wheel_rl', label: 'RL', stroke: '#9085e9', dash: [5, 4] },
  { k: 'wheel_rr', label: 'RR', stroke: '#d55181', dash: [5, 4] },
];

// ---- Pure helpers ----

/**
 * Wheel speed / car speed per sample.
 * null where the car is slower than `minKmh` or data is missing.
 */
export function slipRatio(wheel, speed, minKmh = SLIP_MIN_KMH) {
  return wheel.map((wheelSpeed, i) => {
    const carSpeed = speed[i];
    if (wheelSpeed == null || carSpeed == null || carSpeed < minKmh) return null;

    return wheelSpeed / carSpeed;
  });
}

/** One wheel's slip ratio at sample i (key: e.g. 'wheel_fl'); null like slipRatio. */
export function slipAt(lap, key, i) {
  const wheelSpeed = lap.ch[key]?.[i];
  const carSpeed = lap.ch.speed[i];
  if (wheelSpeed == null || carSpeed == null || carSpeed < SLIP_MIN_KMH) return null;

  return wheelSpeed / carSpeed;
}

const hasWheels = lap => WHEEL_STYLES.some(wheel => wheel.k in lap.ch);

/**
 * Lap whose wheels the slip chart shows.
 * The chosen one, else the reference, else any lap with wheels.
 */
export function pickWheelLap(plotted, chosenId) {
  const withWheels = plotted.filter(hasWheels);
  const shown =
    withWheels.find(lap => lap.id === chosenId) ||
    withWheels.find(lap => lap.isRef) ||
    withWheels[0];

  return shown?.id ?? null;
}

/** A gear as shown: R, N, 1, 2, ...; a dash when unknown. */
export function fmtGear(g) {
  if (g == null) return '—';
  if (g < 0) return 'R';
  if (g === 0) return 'N';

  return String(g);
}

/** The fewest decimals (0-3) that write x exactly, e.g. 0.25 -> 2. */
function decimalsFor(x) {
  for (const decimals of [0, 1, 2, 3]) {
    const scaled = x * 10 ** decimals;
    if (Math.abs(scaled - Math.round(scaled)) < 1e-6) return decimals;
  }

  return 3;
}

/**
 * x-axis tick labels, in km or m:ss.
 * As many decimals as the tick spacing `incr` needs, so ticks never repeat or round.
 */
export function axisLabels(vals, incr, mode) {
  if (mode === 'dist') {
    const decimals = decimalsFor(incr / 1000);
    return vals.map(v => `${(v / 1000).toFixed(decimals)} km`);
  }

  const decimals = decimalsFor(incr);
  // seconds always have 2 digits before the point: "1:05", "1:05.5"
  const secondsWidth = decimals ? 3 + decimals : 2;

  return vals.map(v => {
    // round first, so 119.99999 reads 2:00
    const rounded = Number(v.toFixed(decimals));
    const minutes = Math.floor(rounded / 60);
    const seconds = rounded - minutes * 60;
    const secondsText = seconds.toFixed(decimals).padStart(secondsWidth, '0');

    return `${minutes}:${secondsText}`;
  });
}

/** Gear ticks; with room for fewer than every gear, every 2nd (3rd, ...) gear counted from N. */
export function gearSplits(min, max, maxTicks = Infinity) {
  const lo = Math.ceil(min);
  const hi = Math.floor(max);
  const gearCount = hi - lo + 1;
  const step = Math.max(1, Math.ceil(gearCount / maxTicks));

  const ticks = [];
  for (let gear = lo; gear <= hi; gear++) {
    if (step === 1 || gear % step === 0) ticks.push(gear);
  }

  return ticks;
}

/** y range for a channel; `arrays` hold values already multiplied by spec.scale. */
export function yRange(spec, arrays) {
  if (spec.range) return spec.range;

  let lo = Infinity;
  let hi = -Infinity;
  for (const values of arrays) {
    for (const v of values) {
      if (v == null) continue;
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
  }

  // delta and steering: symmetric around 0, with 15 % headroom
  if (spec.k === 'delta' || spec.sym) {
    const extent = Number.isFinite(lo) ? Math.max(Math.abs(lo), Math.abs(hi)) * 1.15 : 0;
    return extent > 0 ? [-extent, extent] : [-1, 1];
  }

  if (!Number.isFinite(lo)) return [0, 1];

  // gears: half a gear above the top one and below the bottom one
  if (spec.step) return [lo - 0.5, hi + 0.5];

  const pad = (hi - lo) * 0.08 || 1;
  return [lo - pad, hi + pad];
}

/**
 * Put series sampled at different x on one x array: [[xs, ys], ...] -> [mergedXs, ys1, ys2, ...].
 * Where a series has no sample at a merged x the value is `undefined` (uPlot skips undefined when
 * snapping each series' hover dot; null would be a real gap).
 */
export function alignSeries(series) {
  if (series.length === 1) return [series[0][0], series[0][1]];

  const uniqueXs = new Set(series.flatMap(([xs]) => xs));
  const mergedXs = [...uniqueXs].sort((a, b) => a - b);
  const positionOf = new Map(mergedXs.map((x, i) => [x, i]));

  const aligned = series.map(([xs, ys]) => {
    const out = new Array(mergedXs.length).fill(undefined);
    xs.forEach((x, i) => {
      out[positionOf.get(x)] = ys[i];
    });
    return out;
  });

  return [mergedXs, ...aligned];
}

const hasChannel = (lap, spec) => (spec.wheels ? hasWheels(lap) : spec.k in lap.ch);

/** The charts to draw: delta always, every other channel only if some plotted lap has it. */
export function availableSpecs(plotted) {
  return CHANNEL_SPECS.filter(
    spec => spec.k === 'delta' || plotted.some(lap => hasChannel(lap, spec)),
  );
}

/** The charts drawn: the available ones the user has not hidden (hidden: list of spec keys). */
export const visibleSpecs = (plotted, hidden) =>
  availableSpecs(plotted).filter(spec => !hidden.includes(spec.k));

/**
 * The hidden list after pressing All or None.
 * All shows every chart; None hides every chart in `toggles`.
 */
export const hiddenFor = (choice, toggles) => (choice === 'none' ? toggles.map(t => t.k) : []);

/** One show / hide chip per available chart, plus the G-G circle when a lap has G data. */
export function plotToggles(plotted) {
  if (!plotted.length) return [];

  const toggles = availableSpecs(plotted).map(spec => ({ k: spec.k, name: spec.name }));
  if (plotted.some(hasG)) toggles.push({ k: 'gg', name: 'G-G' });

  return toggles;
}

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
        meta: laps.find(lap => lap.id === id),
        color: colors.colorOf(id),
        isRef: id === ref,
        ch: data.channels,
        delta: data.delta,
        xs: mode === 'dist' ? data.channels.dist : data.channels.time,
      };
    });
}

// ---- Chart options ----

/** The shared x axis; only the bottom chart shows it. */
function xAxisFor(last, mode) {
  return {
    ...AXIS,
    size: last ? X_AXIS_H : 0,
    ticks: { ...AXIS.ticks, show: last },
    // minimum px between ticks
    space: mode === 'dist' ? 80 : 60,
    values: (u, vals, axis, space, incr) => {
      if (!last) return vals.map(() => '');

      return axisLabels(vals, incr, mode);
    },
  };
}

/** The y axis of a chart; the gear chart gets one tick per gear, thinned out when short of room. */
function yAxisFor(spec) {
  const axis = {
    ...AXIS,
    size: 52,
    values: (u, vals) => vals.map(v => yTickLabel(spec, v)),
  };

  if (spec.step) {
    axis.splits = (u, axisIndex, min, max) => {
      // at most one tick per 16 CSS pixels, and at least 2
      const cssHeight = u.bbox.height / devicePixelRatio;
      const maxTicks = Math.max(2, Math.floor(cssHeight / 16));

      return gearSplits(min, max, maxTicks);
    };
  }

  return axis;
}

function yTickLabel(spec, v) {
  if (spec.k === 'delta' || spec.wheels) return v.toFixed(1);
  if (spec.k === 'gear') return fmtGear(v);

  return String(Math.round(v));
}

/** uPlot series: x first, then one line per wheel (the slip chart) or per lap. */
function seriesOptions(spec, laps, wheels) {
  if (spec.wheels) return [{}, ...wheels.map(wheelLine)];

  return [{}, ...laps.map(lap => lapLine(lap, spec.step))];
}

function wheelLine(wheel) {
  const line = { stroke: wheel.stroke, width: 1.5, points: { show: false } };
  if (wheel.dash) line.dash = wheel.dash;

  return line;
}

function lapLine(lap, stepped) {
  const line = { stroke: lap.color, width: 1.5, points: { show: false }, spanGaps: true };
  // gears: hold each value until the next sample
  if (stepped) line.paths = uPlot.paths.stepped({ align: 1 });

  return line;
}

/** A faint horizontal line across the chart at y = value. */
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

// ---- Values at the cursor ----

function fmtValue(spec, v) {
  if (v == null) return '—';
  if (spec.k === 'delta') return fmtDelta(v);
  if (spec.k === 'gear') return fmtGear(v);

  return String(Math.round(v));
}

/** A chart header's values at x: one per lap, or one per wheel in the slip chart. */
function valuesHtml(head, x) {
  if (!head.laps.length) {
    return head.spec.k === 'delta' ? '<span class="unit">tick another lap to compare</span>' : '';
  }

  if (head.wheels) return wheelValuesHtml(head.laps[0], head.wheels, x);

  return head.laps.map(lap => lapValueHtml(head.spec, lap, x)).join('');
}

function wheelValuesHtml(lap, wheels, x) {
  const i = bsearchNearest(lap.xs, x);

  return wheels
    .map(wheel => {
      const ratio = slipAt(lap, wheel.k, i);
      const ratioText = ratio == null ? '—' : ratio.toFixed(2);
      const dashClass = wheel.dash ? 'dash' : '';
      const key = `<i class="${dashClass}" style="--c:${wheel.stroke}"></i>`;

      return `<span>${key}${wheel.label} <span class="mono">${ratioText}</span></span>`;
    })
    .join('');
}

function lapValueHtml(spec, lap, x) {
  const i = bsearchNearest(lap.xs, x);
  const raw = spec.k === 'delta' ? lap.delta[i] : lap.ch[spec.k][i];
  const value = raw == null ? null : raw * (spec.scale || 1);

  // delta: 'pos' (red) behind the reference, 'neg' (green) ahead of it
  let cls = '';
  if (spec.k === 'delta' && value != null) cls = value > 0 ? 'pos' : 'neg';

  const key = `<i style="background:${lap.color}"></i>`;
  return `<span>${key}<span class="mono ${cls}">${fmtValue(spec, value)}</span></span>`;
}

// ---- The component ----

/**
 * The charts in `el`, one per visible channel, sharing one cursor and one x zoom.
 * onCursor(x) reports cursor moves; onRange(min, max, full) reports zooms.
 */
export function createPlots(el, state, colors, { onCursor, onRange } = {}) {
  let charts = [];
  // per chart {spec, laps, wheels, vals}: what to write into its header at the cursor
  let heads = [];
  let plotted = [];
  // true while one chart's zoom is copied to the others
  let syncing = false;
  // x range of all the data: 0 to the end of the longest lap
  let full = [0, 1];

  function header(spec, refName, picker = '') {
    const unit = spec.k === 'delta' ? `s vs ${refName}` : spec.unit;
    const name = `<span class="n">${spec.name}</span>`;
    const unitHtml = `<span class="unit">${escapeHtml(unit)}</span>`;

    return `<div class="ph">${name}${unitHtml}${picker}<span class="vals"></span></div>`;
  }

  /** The slip chart's lap: a picker when two or more laps have wheel speeds, else its name. */
  function wheelPicker(wheelLap) {
    const options = plotted.filter(hasWheels);
    if (options.length < 2) {
      const label = escapeHtml(lapLabel(wheelLap.meta, false));
      return `<span class="unit">${label}</span>`;
    }

    const multiSession = new Set(options.map(lap => lap.meta.session_id)).size > 1;
    const optionsHtml = options
      .map(lap => {
        const selected = lap.id === wheelLap.id ? 'selected' : '';
        const label = escapeHtml(lapLabel(lap.meta, multiSession));
        return `<option value="${escapeHtml(lap.id)}" ${selected}>${label}</option>`;
      })
      .join('');

    const selectAttrs = 'class="wheel-pick" aria-label="Lap shown in wheel slip"';
    return `<select ${selectAttrs}>${optionsHtml}</select>`;
  }

  /** The laps a chart draws and their values, multiplied by spec.scale. */
  function seriesFor(spec) {
    const isDelta = spec.k === 'delta';
    // the reference has no delta to itself
    const laps = isDelta
      ? plotted.filter(lap => !lap.isRef && lap.delta)
      : plotted.filter(lap => hasChannel(lap, spec));

    const scale = spec.scale || 1;
    const ys = laps.map(lap => {
      const values = isDelta ? lap.delta : lap.ch[spec.k];
      return values.map(v => (v == null ? null : v * scale));
    });

    return { laps, ys };
  }

  /** The slip chart's one lap, and each wheel's slip ratio on it. */
  function wheelSeriesFor(wheelLap, wheels) {
    const ys = wheels.map(wheel => slipRatio(wheelLap.ch[wheel.k], wheelLap.ch.speed));
    return { laps: [wheelLap], ys };
  }

  /** uPlot data: [xs, ys1, ys2, ...]. */
  function chartData(spec, laps, ys) {
    if (spec.wheels) return [laps[0].xs, ...ys];
    if (laps.length) return alignSeries(laps.map((lap, i) => [lap.xs, ys[i]]));

    // nothing to draw (delta with only the reference): an empty chart over the full x range
    return [[0, full[1]]];
  }

  function destroy() {
    charts.forEach(chart => chart.destroy());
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
    const longest = Math.max(...plotted.map(lap => lap.xs[lap.xs.length - 1]));
    full = [0, longest];
    const ref = plotted.find(lap => lap.isRef);
    const sync = uPlot.sync(`plots-${mode}`);
    const width = el.clientWidth;

    const specs = visibleSpecs(plotted, state.get().hiddenPlots || []);
    if (!specs.length) {
      el.innerHTML = '<div class="none">Every chart is hidden: switch some back on above.</div>';
      return;
    }

    const wheelLapId = pickWheelLap(plotted, state.get().wheelLap);
    const shared = {
      mode,
      width,
      syncKey: sync.key,
      refName: ref ? `Lap ${ref.meta.lap_number}` : 'reference',
      wheelLap: plotted.find(lap => lap.id === wheelLapId),
    };
    specs.forEach((spec, i) => addChart(spec, i === specs.length - 1, shared));
  }

  /** One chart: its header, then the uPlot under it. The last one carries the x axis. */
  function addChart(spec, last, { mode, width, syncKey, refName, wheelLap }) {
    const box = document.createElement('div');
    box.className = 'p';
    box.innerHTML = header(spec, refName, spec.wheels ? wheelPicker(wheelLap) : '');
    el.appendChild(box);

    const picker = box.querySelector('.wheel-pick');
    if (picker) picker.addEventListener('change', e => state.set({ wheelLap: e.target.value }));

    const wheels = spec.wheels ? WHEEL_STYLES.filter(wheel => wheel.k in wheelLap.ch) : null;
    const { laps, ys } = spec.wheels ? wheelSeriesFor(wheelLap, wheels) : seriesFor(spec);
    heads.push({ spec, laps, wheels, vals: box.querySelector('.vals') });

    const range = yRange(spec, ys);
    const opts = {
      width,
      height: spec.h + (last ? X_AXIS_H : 0),
      legend: { show: false },
      padding: [6, 10, last ? 0 : 4, 0],
      cursor: {
        sync: { key: syncKey, setSeries: false },
        drag: { x: true, y: false, setScale: true },
        points: { size: 7, width: 2, stroke: '#0c0d10' },
      },
      scales: {
        // the zoomed range, or all of it
        x: { time: false, range: (u, min, max) => [min ?? full[0], max ?? full[1]] },
        y: { range: () => range },
      },
      axes: [xAxisFor(last, mode), yAxisFor(spec)],
      series: seriesOptions(spec, laps, wheels),
      hooks: { setCursor: [onSetCursor], setScale: [onSetScale] },
    };

    // delta: level with the reference; wheel slip: the wheel turning at car speed
    if (spec.k === 'delta') opts.hooks.drawAxes = [u => refLine(u, 0)];
    if (spec.wheels) opts.hooks.drawAxes = [u => refLine(u, 1)];

    charts.push(new uPlot(opts, chartData(spec, laps, ys), box));
  }

  /**
   * uPlot moves the cursor in every synced chart; the top one reports it, so each move counts once.
   * (Before the first chart is in `charts`, the one being built reports.)
   */
  function onSetCursor(u) {
    const left = u.cursor.left;
    if (left == null || left < 0) return;

    const x = u.posToVal(left, 'x');
    const isTop = u === charts[0] || !charts[0];
    if (!isTop) return;

    showValues(x);
    onCursor?.(x);
  }

  /** Zooming one chart zooms the others to the same x range. */
  function onSetScale(u, key) {
    if (key !== 'x' || syncing) return;

    syncing = true;
    const { min, max } = u.scales.x;
    for (const chart of charts) {
      if (chart !== u) chart.setScale('x', { min, max });
    }
    syncing = false;

    onRange?.(min, max, full);
  }

  /** Write every chart's values at x into its header. */
  function showValues(x) {
    for (const head of heads) {
      head.vals.innerHTML = valuesHtml(head, x);
    }
  }

  return {
    rebuild,
    destroy,
    showValues,

    setCursorX(x) {
      const u = charts[0];
      if (!u) return;

      // setCursor(opts, fireHooks, publish): without publish = true uPlot moves only this chart,
      // not the synced ones
      u.setCursor({ left: u.valToPos(x, 'x'), top: 10 }, true, true);
    },

    resetZoom() {
      charts.forEach(chart => chart.setScale('x', { min: full[0], max: full[1] }));
    },

    /** Zoom every chart to [lo, hi] (the setScale hook syncs the rest and reports the range). */
    setRange(lo, hi) {
      const first = charts[0];
      if (!first) return;

      first.setScale('x', { min: Math.max(full[0], lo), max: Math.min(full[1], hi) });
    },

    resize() {
      charts.forEach(chart => chart.setSize({ width: el.clientWidth, height: chart.height }));
    },

    laps: () => plotted,
  };
}
