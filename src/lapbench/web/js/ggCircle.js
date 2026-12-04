// G-G circle: sideways against forward/back G for every plotted lap; follows the plots' cursor
// and zoom.

// canvas size and the gap around the outer ring, in CSS px
const SIZE = 360;
const PAD = 24;

// centre and outer ring radius
const C = SIZE / 2;
const R = SIZE / 2 - PAD;

const RING = 'rgba(255,255,255,0.07)';
const AXIS = 'rgba(255,255,255,0.14)';
const LABEL = '#6b7380';
const HALO = '#131519';
const FONT = '10px "Geist Mono", ui-monospace, monospace';

// ---- pure helpers ----

export const hasG = lap => 'g_lat' in lap.ch && 'g_lon' in lap.ch;

/**
 * Outer ring in whole g: the 99.5th percentile of |G| rounded up, so a kerb strike doesn't
 * shrink the circle.
 */
export function ggExtent(laps) {
  const magnitudes = [];
  for (const lap of laps) {
    for (const key of ['g_lat', 'g_lon']) {
      for (const v of lap.ch[key]) {
        if (v != null) magnitudes.push(Math.abs(v));
      }
    }
  }
  if (!magnitudes.length) return 1;

  // the percentile, interpolated between the two samples either side of it
  magnitudes.sort((a, b) => a - b);
  const pos = 0.995 * (magnitudes.length - 1);
  const i = Math.floor(pos);
  const next = Math.min(i + 1, magnitudes.length - 1);
  const percentile = magnitudes[i] + (magnitudes[next] - magnitudes[i]) * (pos - i);

  // the epsilon stops float noise just above a whole g from adding a ring
  return Math.max(1, Math.ceil(percentile - 1e-9));
}

/** Index of the first value in sorted `xs` that is at least `v`; xs.length if there is none. */
function firstAtLeast(xs, v) {
  let lo = 0;
  let hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] < v) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/**
 * [first, last] sample indices with x inside `range` ([lo, hi], or null for the whole lap); null
 * if none.
 */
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

/** G to two decimals with an explicit sign; a dash for no value. */
export function fmtG(v) {
  if (v == null) return '—';

  // the sign of the rounded value, so −0.001 shows as +0.00
  const rounded = Math.round(v * 100) / 100;
  const sign = rounded >= 0 ? '+' : '−';
  const digits = Math.abs(rounded).toFixed(2);
  return `${sign}${digits}`;
}

/** One lap's "sideways / forward" G at sample i (undefined when the cursor is off the lap). */
function cursorValueHtml(lap, i) {
  const lat = i == null ? null : lap.ch.g_lat[i];
  const lon = i == null ? null : lap.ch.g_lon[i];
  const values = `${fmtG(lat)} / ${fmtG(lon)}`;
  return `<span><i style="background:${lap.color}"></i><span class="mono">${values}</span></span>`;
}

// ---- component ----

export function createGG(el) {
  el.innerHTML =
    '<div class="ph">' +
    '<span class="n">G-G</span>' +
    '<span class="unit">sideways · forward/back, g</span>' +
    '<span class="vals"></span>' +
    '</div>' +
    '<div class="gg-c"><canvas></canvas><canvas></canvas></div>';

  // rings, axes, traces and labels on the bottom canvas; the cursor dots on the top one
  const [base, top] = el.querySelectorAll('canvas');
  const vals = el.querySelector('.vals');

  let laps = [];
  let range = null;
  let extent = 1;

  const xy = (lat, lon) => ggXY(lat, lon, R, extent, C);

  /** Size a canvas for the screen's pixel density (which also clears it); returns its context. */
  function prepareCanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    canvas.width = SIZE * dpr;
    canvas.height = SIZE * dpr;
    canvas.style.height = `${SIZE}px`;
    canvas.style.width = `${SIZE}px`;

    // draw in CSS px
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  }

  function drawBase() {
    const ctx = prepareCanvas(base);

    // a ring per whole g, the outer one as strong as the axes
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

    // last, with a halo, so the traces never hide them
    drawLabels(ctx);
  }

  function drawLabels(ctx) {
    ctx.font = FONT;
    ctx.lineWidth = 3;
    ctx.lineJoin = 'round';
    ctx.strokeStyle = HALO;
    ctx.fillStyle = LABEL;

    function label(text, x, y, align, baseline) {
      ctx.textAlign = align;
      ctx.textBaseline = baseline;
      ctx.strokeText(text, x, y);
      ctx.fillText(text, x, y);
    }

    // each ring's value just outside it, up and to the right at 45°
    for (let g = 1; g <= extent; g++) {
      const offset = ((R * g) / extent) * Math.SQRT1_2;
      label(`${g} g`, C + offset + 3, C - offset - 1, 'left', 'bottom');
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

    for (const lap of laps) {
      const span = rangeIndices(lap.xs, range);
      if (!span) continue;

      const lat = lap.ch.g_lat;
      const lon = lap.ch.g_lon;
      ctx.strokeStyle = lap.color;
      ctx.beginPath();

      // lift the pen over missing samples rather than bridging them with a straight line
      let penDown = false;
      for (let i = span[0]; i <= span[1]; i++) {
        if (lat[i] == null || lon[i] == null) {
          penDown = false;
          continue;
        }

        const [x, y] = xy(lat[i], lon[i]);
        if (penDown) ctx.lineTo(x, y);
        else ctx.moveTo(x, y);
        penDown = true;
      }

      ctx.stroke();
    }

    ctx.globalAlpha = 1;
  }

  /** idx: {lapId: sample index} from the plots / map cursor, or null to clear. */
  function setCursor(idx) {
    const ctx = prepareCanvas(top);
    if (!idx) {
      vals.innerHTML = '';
      return;
    }

    vals.innerHTML = laps.map(lap => cursorValueHtml(lap, idx[lap.id])).join('');

    for (const lap of laps) {
      const i = idx[lap.id];
      if (i == null || lap.ch.g_lat[i] == null || lap.ch.g_lon[i] == null) continue;

      const [x, y] = xy(lap.ch.g_lat[i], lap.ch.g_lon[i]);
      ctx.beginPath();
      ctx.arc(x, y, 5, 0, 2 * Math.PI);
      ctx.fillStyle = lap.color;
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = '#0c0d10';
      ctx.stroke();
    }
  }

  return {
    /**
     * plotted: from plots.laps(). Laps without both G channels are left out, and with none left
     * the circle is hidden.
     */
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
