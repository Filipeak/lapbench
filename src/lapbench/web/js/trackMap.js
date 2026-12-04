// SVG track map: real edges, racing lines, cursor dots; wheel zoom, drag pan, maximize, hover-to-cursor.

import { GAIN_COLORS } from './gainLine.js';

const NS = 'http://www.w3.org/2000/svg';
const WHEEL_STEP = 1.18,
  DOT_PX = 5.5,
  HOVER_PX = 25,
  LABEL_PX = 11,
  CLICK_SLOP_PX = 4;

// ---- pure helpers (boxes are [x, y, w, h] in world units; y is AC's z, pointing down the screen) ----

export function fitBox([x, y, w, h], aspect) {
  if (w / h > aspect) {
    const nh = w / aspect;
    return [x, y - (nh - h) / 2, w, nh];
  }
  const nw = h * aspect;
  return [x - (nw - w) / 2, y, nw, h];
}

export function zoomAt([x, y, w, h], px, py, f) {
  return [px - (px - x) * f, py - (py - y) * f, w * f, h * f];
}

export function nearestIndex(xs, zs, x, z) {
  let best = -1,
    bd = Infinity;
  for (let i = 0; i < xs.length; i++) {
    if (xs[i] == null || zs[i] == null) continue;
    const d = (xs[i] - x) ** 2 + (zs[i] - z) ** 2;
    if (d < bd) {
      bd = d;
      best = i;
    }
  }
  return { i: best, d: Math.sqrt(bd) };
}

export function boundsOf(lines) {
  let x0 = Infinity,
    z0 = Infinity,
    x1 = -Infinity,
    z1 = -Infinity;
  for (const line of lines) {
    if (!line) continue;
    for (let i = 0; i < line.x.length; i++) {
      const x = line.x[i],
        z = line.z[i];
      if (x == null || z == null) continue;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (z < z0) z0 = z;
      if (z > z1) z1 = z;
    }
  }
  return Number.isFinite(x0) ? [x0, z0, x1 - x0, z1 - z0] : null;
}

/** Box around the parts of the laps whose axis value (dist or time) lies in [lo, hi]. */
export function bboxForRange(laps, lo, hi, padFrac = 0.15, padMin = 10) {
  const pick = laps.map(l => {
    const x = [],
      z = [];
    l.xs.forEach((a, i) => {
      if (a >= lo && a <= hi) {
        x.push(l.x[i]);
        z.push(l.z[i]);
      }
    });
    return { x, z };
  });
  const b = boundsOf(pick);
  if (!b) return null;
  const pad = Math.max(b[2], b[3]) * padFrac + padMin;
  return [b[0] - pad, b[1] - pad, b[2] + 2 * pad, b[3] + 2 * pad];
}

// right, left, below, above, then the diagonals (screen y points down)
const SIDES = [
  [1, 0],
  [-1, 0],
  [0, 1],
  [0, -1],
  [1, -1],
  [1, 1],
  [-1, -1],
  [-1, 1],
];
const overlapArea = (a, b) =>
  Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0)) *
  Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));

/**
 * Where to put each marker's label, in screen pixels. items: [{x, y, r, w, h}] in priority order;
 * centre: [x, y] of the track. Each label prefers the side facing away from the centre, and takes the
 * first side that covers no dot and no label placed before it; if every side is taken, the least
 * crowded one. Returns [{tx, ty, anchor, box}] in the same order (tx, ty = SVG text position).
 */
export function placeLabels(items, [cx, cy]) {
  const dots = items.map(it => ({
    x0: it.x - it.r,
    x1: it.x + it.r,
    y0: it.y - it.r,
    y1: it.y + it.r,
  }));
  const placed = [];
  return items.map((it, k) => {
    const out = [it.x - cx, it.y - cy];
    const facing = ([sx, sy]) => (sx * out[0] + sy * out[1]) / Math.hypot(sx, sy);
    const options = [...SIDES]
      .sort((a, b) => facing(b) - facing(a))
      .map(([sx, sy]) => {
        // beside the dot (sides), under / over it (centred), or beside it raised / lowered clear of its centre (diagonals)
        const gx = sy ? it.r + 2 : it.r + 4,
          gy = sx ? 1 : it.r + 2;
        const x0 = sx > 0 ? it.x + gx : sx < 0 ? it.x - gx - it.w : it.x - it.w / 2;
        const y0 = sy > 0 ? it.y + gy : sy < 0 ? it.y - gy - it.h : it.y - it.h / 2;
        const box = { x0, x1: x0 + it.w, y0, y1: y0 + it.h };
        const crowd =
          placed.reduce((sum, p) => sum + overlapArea(box, p), 0) +
          dots.reduce((sum, d, j) => sum + (j === k ? 0 : overlapArea(box, d)), 0);
        return {
          box,
          crowd,
          ty: y0 + it.h * 0.8,
          ...(sx > 0
            ? { tx: x0, anchor: 'start' }
            : sx < 0
              ? { tx: x0 + it.w, anchor: 'end' }
              : { tx: it.x, anchor: 'middle' }),
        };
      });
    const pick = options.reduce((best, o) => (o.crowd < best.crowd ? o : best)); // first of the least crowded
    placed.push(pick.box);
    return { tx: pick.tx, ty: pick.ty, anchor: pick.anchor, box: pick.box };
  });
}

// ---- component ----

const el = (tag, attrs, parent) => {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
};
const points = (xs, zs) => {
  const out = [];
  for (let i = 0; i < xs.length; i++)
    if (xs[i] != null && zs[i] != null) out.push(`${xs[i]},${zs[i]}`);
  return out.join(' ');
};
const LINE = { fill: 'none', 'vector-effect': 'non-scaling-stroke', 'stroke-linejoin': 'round' };

export function createTrackMap(
  { wrap, svg, panel, backdrop, maxBtn },
  { onHoverX, onCornerClick } = {},
) {
  const gTrack = el('g', {}, svg),
    gLaps = el('g', {}, svg),
    gCorners = el('g', {}, svg),
    gDots = el('g', {}, svg);
  let geometry = null,
    laps = [],
    dots = [],
    vb = [0, 0, 1, 1],
    drag = null,
    lastIdx = null;
  let corners = [],
    downAt = null; // corner markers: [{i, x, z, r (px), color, label, selected}]
  let gain = null; // {id, levels}: that lap drawn in gain / loss colours, the others dimmed
  let showingAll = true; // whole track in view: refit (not just re-aspect) when the panel resizes

  const aspect = () => {
    const r = wrap.getBoundingClientRect();
    return r.width > 0 && r.height > 0 ? r.width / r.height : 1.6;
  };
  const pxPerUnit = () => wrap.getBoundingClientRect().width / vb[2] || 1;

  function setVB(box, all = false) {
    showingAll = all;
    vb = box;
    svg.setAttribute('viewBox', box.join(' '));
    const r = DOT_PX / pxPerUnit();
    dots.forEach(d => d.setAttribute('r', r));
    drawCorners();
  }

  function fullBox() {
    const b = geometry
      ? boundsOf([geometry.left, geometry.right, geometry.center])
      : boundsOf(laps);
    if (!b) return [0, 0, 100, 100];
    const pad = Math.max(b[2], b[3]) * 0.04 + 10;
    return [b[0] - pad, b[1] - pad, b[2] + 2 * pad, b[3] + 2 * pad];
  }

  function drawTrack() {
    gTrack.innerHTML = '';
    if (!geometry) return;
    const { left, right } = geometry;
    if (left && right) {
      el(
        'polygon',
        {
          points: `${points(left.x, left.z)} ${points([...right.x].reverse(), [...right.z].reverse())}`,
          fill: '#20242b',
        },
        gTrack,
      );
      el(
        'polyline',
        { ...LINE, points: points(left.x, left.z), stroke: '#5a626e', 'stroke-width': 1 },
        gTrack,
      );
      el(
        'polyline',
        { ...LINE, points: points(right.x, right.z), stroke: '#5a626e', 'stroke-width': 1 },
        gTrack,
      );
      el(
        'line',
        {
          ...LINE,
          x1: left.x[0],
          y1: left.z[0],
          x2: right.x[0],
          y2: right.z[0],
          stroke: '#eceef1',
          'stroke-width': 2,
        },
        gTrack,
      );
    }
  }

  function drawLaps() {
    gLaps.innerHTML = '';
    gDots.innerHTML = '';
    const painted = gain && laps.find(l => l.id === gain.id && gain.levels.length === l.x.length);
    for (const l of laps) {
      if (l !== painted)
        el(
          'polyline',
          {
            ...LINE,
            points: points(l.x, l.z),
            stroke: l.color,
            'stroke-width': 1.6,
            'stroke-opacity': painted ? 0.3 : 1,
          },
          gLaps,
        );
    }
    if (painted) drawGain(painted, gain.levels);
    dots = laps.map(l =>
      el(
        'circle',
        {
          fill: l.color,
          stroke: '#0c0d10',
          'stroke-width': 2,
          'vector-effect': 'non-scaling-stroke',
          cx: l.x[0],
          cy: l.z[0],
          visibility: 'hidden',
        },
        gDots,
      ),
    );
    setVB(vb, showingAll);
  }

  /** Corner markers keep a constant size on screen, so they are redrawn whenever the view box changes. */
  function drawCorners() {
    gCorners.innerHTML = '';
    const u = 1 / pxPerUnit();
    for (const c of corners) {
      if (c.selected)
        el(
          'circle',
          {
            cx: c.x,
            cy: c.z,
            r: (c.r + 3.5) * u,
            fill: 'none',
            stroke: '#eceef1',
            'stroke-width': 1.4,
            'vector-effect': 'non-scaling-stroke',
          },
          gCorners,
        );
      const dot = el(
        'circle',
        {
          cx: c.x,
          cy: c.z,
          r: c.r * u,
          fill: c.color,
          'fill-opacity': 0.9,
          stroke: '#0c0d10',
          'stroke-width': 1,
          'vector-effect': 'non-scaling-stroke',
          class: 'corner-dot',
        },
        gCorners,
      );
      dot.dataset.i = c.i;
    }
    const named = corners.filter(c => c.label);
    if (!named.length) return;
    const centre = [
      named.reduce((a, c) => a + c.x, 0) / named.length / u,
      named.reduce((a, c) => a + c.z, 0) / named.length / u,
    ];
    const order = [...named].sort(
      (a, b) => b.selected - a.selected || b.strong - a.strong || b.r - a.r,
    ); // most important first
    const spots = placeLabels(
      order.map(c => ({
        x: c.x / u,
        y: c.z / u,
        r: c.r,
        w: c.label.length * LABEL_PX * 0.56,
        h: LABEL_PX,
      })),
      centre,
    );
    order.forEach((c, k) => {
      const s = spots[k];
      const t = el(
        'text',
        {
          x: s.tx * u,
          y: s.ty * u,
          'text-anchor': s.anchor,
          'font-size': LABEL_PX * u,
          'stroke-width': 3 * u,
          class: `corner-label${c.strong || c.selected ? ' strong' : ''}`,
        },
        gCorners,
      );
      t.textContent = c.label;
    });
  }

  /** One polyline per run of samples with the same gain level, each joined to the next. */
  function drawGain(l, levels) {
    let start = 0;
    for (let i = 1; i <= l.x.length; i++) {
      if (i < l.x.length && levels[i] === levels[start]) continue;
      const end = Math.min(i, l.x.length - 1);
      el(
        'polyline',
        {
          ...LINE,
          points: points(l.x.slice(start, end + 1), l.z.slice(start, end + 1)),
          stroke: GAIN_COLORS[levels[start] + 3],
          'stroke-width': 3,
          'stroke-linecap': 'round',
        },
        gLaps,
      );
      start = i;
    }
  }

  function fitAll() {
    setVB(fitBox(fullBox(), aspect()), true);
  }
  const refit = () => (showingAll ? fitAll() : setVB(fitBox(vb, aspect())));

  // -- interaction --
  wrap.addEventListener(
    'wheel',
    e => {
      e.preventDefault();
      const r = wrap.getBoundingClientRect();
      const px = vb[0] + ((e.clientX - r.left) / r.width) * vb[2],
        py = vb[1] + ((e.clientY - r.top) / r.height) * vb[3];
      setVB(zoomAt(vb, px, py, e.deltaY > 0 ? WHEEL_STEP : 1 / WHEEL_STEP));
    },
    { passive: false },
  );
  wrap.addEventListener('mousedown', e => {
    downAt = { x: e.clientX, y: e.clientY };
    if (e.button !== 0 || e.target.closest('button, .ro-float')) return;
    drag = { x: e.clientX, y: e.clientY, vb: vb.slice() };
    wrap.classList.add('dragging');
  });
  window.addEventListener('mousemove', e => {
    if (!drag) return;
    const r = wrap.getBoundingClientRect();
    setVB([
      drag.vb[0] - ((e.clientX - drag.x) / r.width) * vb[2],
      drag.vb[1] - ((e.clientY - drag.y) / r.height) * vb[3],
      vb[2],
      vb[3],
    ]);
  });
  window.addEventListener('mouseup', () => {
    drag = null;
    wrap.classList.remove('dragging');
  });
  gCorners.addEventListener('click', e => {
    const dot = e.target.closest('.corner-dot');
    const still = downAt && Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y) <= CLICK_SLOP_PX;
    if (dot && still) onCornerClick?.(Number(dot.dataset.i)); // a click, not the end of a drag
  });
  wrap.addEventListener('dblclick', e => {
    if (!e.target.closest('button, .ro-float')) fitAll();
  });
  wrap.querySelectorAll('.map-ctl button[data-z]').forEach(b =>
    b.addEventListener('click', () => {
      if (b.dataset.z === 'fit') return fitAll();
      const f = Number(b.dataset.z);
      setVB(zoomAt(vb, vb[0] + vb[2] / 2, vb[1] + vb[3] / 2, f));
    }),
  );
  svg.addEventListener('mousemove', e => {
    if (drag || !laps.length || !onHoverX) return;
    const r = wrap.getBoundingClientRect();
    const x = vb[0] + ((e.clientX - r.left) / r.width) * vb[2],
      z = vb[1] + ((e.clientY - r.top) / r.height) * vb[3];
    let best = null;
    for (const l of laps) {
      const n = nearestIndex(l.x, l.z, x, z);
      if (n.i >= 0 && (!best || n.d < best.d)) best = { ...n, lap: l };
    }
    if (best && best.d * pxPerUnit() <= HOVER_PX) onHoverX(best.lap.xs[best.i]);
  });

  function setMax(on) {
    panel.classList.toggle('max', on);
    backdrop.classList.toggle('on', on);
    maxBtn.textContent = on ? '✕' : '⛶';
    maxBtn.title = on ? 'Close (Esc)' : 'Maximize (Esc to close)';
    refit();
  }
  maxBtn.addEventListener('click', () => setMax(!panel.classList.contains('max')));
  backdrop.addEventListener('click', () => setMax(false));
  window.addEventListener('keydown', e => {
    if (e.key === 'Escape' && panel.classList.contains('max')) setMax(false);
  });
  window.addEventListener('resize', refit);

  return {
    setGeometry(g) {
      geometry = g;
      drawTrack();
      fitAll();
    },
    /** plotted laps from plots.laps(): {id, color, xs, ch: {x, z}} */
    setLaps(plotted) {
      laps = plotted.map(l => ({ id: l.id, color: l.color, xs: l.xs, x: l.ch.x, z: l.ch.z }));
      drawLaps();
      if (!geometry) fitAll();
      if (lastIdx) this.setCursor(lastIdx);
    },
    setCursor(idx) {
      lastIdx = idx;
      laps.forEach((l, k) => {
        const i = idx ? idx[l.id] : null;
        const show = i != null && l.x[i] != null;
        dots[k].setAttribute('visibility', show ? 'visible' : 'hidden');
        if (show) {
          dots[k].setAttribute('cx', l.x[i]);
          dots[k].setAttribute('cy', l.z[i]);
        }
      });
    },
    /** Draw one lap in gain / loss colours ({id, levels} from gainLine.js) and dim the rest; null = lap colours. */
    setGain(g) {
      gain = g;
      drawLaps();
      if (lastIdx) this.setCursor(lastIdx);
    },
    /** Corner markers from corners.js markers(); [] removes them. */
    setCorners(list) {
      corners = list;
      drawCorners();
    },
    fitRange(lo, hi) {
      const box = bboxForRange(laps, lo, hi);
      if (box) setVB(fitBox(box, aspect()));
    },
    fitAll,
    setMax,
    refit,
  };
}
