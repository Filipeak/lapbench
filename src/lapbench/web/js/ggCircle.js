// G-G circle: sideways against forward/back G for every plotted lap; follows the plots' cursor and zoom.

const SIZE = 360,
  PAD = 24;
const C = SIZE / 2,
  R = SIZE / 2 - PAD;
const RING = 'rgba(255,255,255,0.07)',
  AXIS = 'rgba(255,255,255,0.14)',
  LABEL = '#6b7380',
  HALO = '#131519';
const FONT = '10px "Geist Mono", ui-monospace, monospace';

// ---- pure helpers ----

export const hasG = lap => 'g_lat' in lap.ch && 'g_lon' in lap.ch;

/** Outer ring in whole g: the 99.5th percentile of |G| rounded up, so a kerb strike doesn't shrink the circle. */
export function ggExtent(laps) {
  const all = [];
  for (const l of laps)
    for (const k of ['g_lat', 'g_lon'])
      for (const v of l.ch[k]) if (v != null) all.push(Math.abs(v));
  if (!all.length) return 1;
  all.sort((a, b) => a - b);
  const pos = 0.995 * (all.length - 1),
    i = Math.floor(pos);
  const p = all[i] + (all[Math.min(i + 1, all.length - 1)] - all[i]) * (pos - i);
  return Math.max(1, Math.ceil(p - 1e-9));
}

const firstAtLeast = (xs, v) => {
  let a = 0,
    b = xs.length;
  while (a < b) {
    const m = (a + b) >> 1;
    if (xs[m] < v) a = m + 1;
    else b = m;
  }
  return a;
};

/** [first, last] sample indices with x inside `range` ([lo, hi], or null for the whole lap); null if none. */
export function rangeIndices(xs, range) {
  if (!xs.length) return null;
  if (!range) return [0, xs.length - 1];
  const first = firstAtLeast(xs, range[0]);
  let last = firstAtLeast(xs, range[1]);
  if (last >= xs.length || xs[last] > range[1]) last -= 1;
  return first <= last ? [first, last] : null;
}

/** Canvas position of (lat, lon) g: right-hand corners right of the centre, braking below it. */
export const ggXY = (lat, lon, radiusPx, extent, centre = radiusPx) => [
  centre + (lat / extent) * radiusPx,
  centre - (lon / extent) * radiusPx,
];

export function fmtG(v) {
  if (v == null) return '—';
  const r = Math.round(v * 100) / 100;
  return `${r >= 0 ? '+' : '−'}${Math.abs(r).toFixed(2)}`;
}

// ---- component ----

export function createGG(el) {
  el.innerHTML =
    '<div class="ph"><span class="n">G-G</span><span class="unit">sideways · forward/back, g</span>' +
    '<span class="vals"></span></div><div class="gg-c"><canvas></canvas><canvas></canvas></div>';
  const [base, top] = el.querySelectorAll('canvas');
  const vals = el.querySelector('.vals');
  let laps = [],
    range = null,
    extent = 1;
  const xy = (lat, lon) => ggXY(lat, lon, R, extent, C);

  function prep(canvas) {
    const dpr = window.devicePixelRatio || 1;
    canvas.width = SIZE * dpr;
    canvas.height = SIZE * dpr;
    canvas.style.width = canvas.style.height = `${SIZE}px`;
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  }

  function drawBase() {
    const ctx = prep(base);
    ctx.lineWidth = 1;
    for (let g = 1; g <= extent; g++) {
      ctx.strokeStyle = g === extent ? AXIS : RING;
      ctx.beginPath();
      ctx.arc(C, C, (R * g) / extent, 0, 2 * Math.PI);
      ctx.stroke();
    }
    ctx.strokeStyle = AXIS;
    ctx.beginPath();
    ctx.moveTo(C - R, C);
    ctx.lineTo(C + R, C);
    ctx.moveTo(C, C - R);
    ctx.lineTo(C, C + R);
    ctx.stroke();
    drawTraces(ctx);
    drawLabels(ctx); // last, with a halo, so the traces never hide them
  }

  function drawLabels(ctx) {
    ctx.font = FONT;
    ctx.lineWidth = 3;
    ctx.lineJoin = 'round';
    ctx.strokeStyle = HALO;
    ctx.fillStyle = LABEL;
    const label = (text, x, y, align, baseline) => {
      ctx.textAlign = align;
      ctx.textBaseline = baseline;
      ctx.strokeText(text, x, y);
      ctx.fillText(text, x, y);
    };
    for (let g = 1; g <= extent; g++) {
      const d = ((R * g) / extent) * Math.SQRT1_2;
      label(`${g} g`, C + d + 3, C - d - 1, 'left', 'bottom');
    }
    label('accel', C, C - R - 5, 'center', 'bottom');
    label('brake', C, C + R + 5, 'center', 'top');
    label('left', C - R + 4, C - 3, 'left', 'bottom');
    label('right', C + R - 4, C - 3, 'right', 'bottom');
  }

  function drawTraces(ctx) {
    ctx.lineWidth = 1;
    ctx.lineJoin = 'round';
    ctx.globalAlpha = 0.75;
    for (const l of laps) {
      const span = rangeIndices(l.xs, range);
      if (!span) continue;
      const lat = l.ch.g_lat,
        lon = l.ch.g_lon;
      ctx.strokeStyle = l.color;
      ctx.beginPath();
      let pen = false;
      for (let i = span[0]; i <= span[1]; i++) {
        if (lat[i] == null || lon[i] == null) {
          pen = false;
          continue;
        }
        const [x, y] = xy(lat[i], lon[i]);
        if (pen) ctx.lineTo(x, y);
        else ctx.moveTo(x, y);
        pen = true;
      }
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }

  /** idx: {lapId: sample index} from the plots / map cursor, or null to clear. */
  function setCursor(idx) {
    const ctx = prep(top);
    if (!idx) {
      vals.innerHTML = '';
      return;
    }
    vals.innerHTML = laps
      .map(l => {
        const i = idx[l.id];
        const lat = i == null ? null : l.ch.g_lat[i],
          lon = i == null ? null : l.ch.g_lon[i];
        return `<span><i style="background:${l.color}"></i><span class="mono">${fmtG(lat)} / ${fmtG(lon)}</span></span>`;
      })
      .join('');
    for (const l of laps) {
      const i = idx[l.id];
      if (i == null || l.ch.g_lat[i] == null || l.ch.g_lon[i] == null) continue;
      const [x, y] = xy(l.ch.g_lat[i], l.ch.g_lon[i]);
      ctx.beginPath();
      ctx.arc(x, y, 5, 0, 2 * Math.PI);
      ctx.fillStyle = l.color;
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = '#0c0d10';
      ctx.stroke();
    }
  }

  return {
    /** plotted: from plots.laps(); laps without both G channels are left out, and none hides the circle. */
    setLaps(plotted, xRange = null) {
      laps = plotted.filter(hasG);
      el.hidden = laps.length === 0;
      extent = ggExtent(laps);
      range = xRange;
      drawBase();
      setCursor(null);
    },
    setRange(xRange) {
      range = xRange;
      drawBase();
    },
    setCursor,
  };
}
