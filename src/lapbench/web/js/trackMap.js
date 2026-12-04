// SVG track map: real edges, racing lines, cursor dots.
// Wheel zoom, drag pan, maximize, and hovering a line moves the cursor there.

import { GAIN_COLORS } from './gainLine.js';

const NS = 'http://www.w3.org/2000/svg';
const WHEEL_STEP = 1.18; // zoom factor per mouse wheel step
const DOT_PX = 5.5; // cursor dot radius
const HOVER_PX = 25; // hovering this close to a line moves the cursor
const LABEL_PX = 11; // corner label font size
const CLICK_SLOP_PX = 4; // moving less than this between press and release still clicks

// ---- Pure helpers ----
// Boxes are [x, y, w, h] in world units; y is AC's z, pointing down the screen.

/** Grow the box's short side, around its centre, to the aspect ratio (width / height). */
export function fitBox([x, y, w, h], aspect) {
  if (w / h > aspect) {
    const taller = w / aspect;
    return [x, y - (taller - h) / 2, w, taller];
  }

  const wider = h * aspect;
  return [x - (wider - w) / 2, y, wider, h];
}

/** Scale the box by f around the point (px, py), which stays where it is on screen. */
export function zoomAt([x, y, w, h], px, py, f) {
  const left = px - (px - x) * f;
  const top = py - (py - y) * f;

  return [left, top, w * f, h * f];
}

/** The sample of (xs, zs) nearest to (x, z): its index i (-1 if none) and distance d. */
export function nearestIndex(xs, zs, x, z) {
  let best = -1;
  let bestSquared = Infinity;
  for (let i = 0; i < xs.length; i++) {
    if (xs[i] == null || zs[i] == null) continue;

    const squared = (xs[i] - x) ** 2 + (zs[i] - z) ** 2;
    if (squared < bestSquared) {
      bestSquared = squared;
      best = i;
    }
  }

  return { i: best, d: Math.sqrt(bestSquared) };
}

/**
 * The box around every point of `lines` ([{x, z}]), skipping null lines and points.
 * null when there are none.
 */
export function boundsOf(lines) {
  let x0 = Infinity;
  let z0 = Infinity;
  let x1 = -Infinity;
  let z1 = -Infinity;

  for (const line of lines) {
    if (!line) continue;

    for (let i = 0; i < line.x.length; i++) {
      const x = line.x[i];
      const z = line.z[i];
      if (x == null || z == null) continue;

      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (z < z0) z0 = z;
      if (z > z1) z1 = z;
    }
  }

  if (!Number.isFinite(x0)) return null;

  return [x0, z0, x1 - x0, z1 - z0];
}

/** The box grown by `pad` on every side. */
function padBox([x, y, w, h], pad) {
  return [x - pad, y - pad, w + 2 * pad, h + 2 * pad];
}

/** Box around the parts of the laps whose axis value (dist or time) lies in [lo, hi]. */
export function bboxForRange(laps, lo, hi, padFrac = 0.15, padMin = 10) {
  const parts = laps.map(lap => {
    const x = [];
    const z = [];
    lap.xs.forEach((axisValue, i) => {
      if (axisValue >= lo && axisValue <= hi) {
        x.push(lap.x[i]);
        z.push(lap.z[i]);
      }
    });
    return { x, z };
  });

  const bounds = boundsOf(parts);
  if (!bounds) return null;

  const [, , width, height] = bounds;
  const pad = Math.max(width, height) * padFrac + padMin;
  return padBox(bounds, pad);
}

// Right, left, below, above, then the diagonals (screen y points down).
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

/** The area where two {x0, x1, y0, y1} boxes overlap; 0 if they do not. */
function overlapArea(a, b) {
  const width = Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0));
  const height = Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));

  return width * height;
}

/**
 * Where to put each marker's label, in screen pixels.
 * items: [{x, y, r, w, h}] in priority order; centre: [x, y] of the track. Each label prefers the
 * side facing away from the centre, and takes the first side that covers no dot and no label
 * placed before it; if every side is taken, the least crowded one. Returns [{tx, ty, anchor, box}]
 * in the same order (tx, ty = SVG text position).
 */
export function placeLabels(items, [cx, cy]) {
  const dots = items.map(item => ({
    x0: item.x - item.r,
    x1: item.x + item.r,
    y0: item.y - item.r,
    y1: item.y + item.r,
  }));
  const placed = [];

  return items.map((item, k) => {
    const outward = [item.x - cx, item.y - cy];
    const facing = ([sx, sy]) => (sx * outward[0] + sy * outward[1]) / Math.hypot(sx, sy);
    const sides = [...SIDES].sort((a, b) => facing(b) - facing(a));
    const otherDots = dots.filter((_, j) => j !== k);

    const options = sides.map(side => {
      const spot = labelSpot(item, side);
      const overLabels = placed.reduce((sum, box) => sum + overlapArea(spot.box, box), 0);
      const overDots = otherDots.reduce((sum, dot) => sum + overlapArea(spot.box, dot), 0);
      return { ...spot, crowd: overLabels + overDots };
    });

    // the first of the least crowded
    const pick = options.reduce((best, option) => (option.crowd < best.crowd ? option : best));
    placed.push(pick.box);

    return { tx: pick.tx, ty: pick.ty, anchor: pick.anchor, box: pick.box };
  });
}

/**
 * A label on one side of its dot: its box, and the SVG text position and anchor.
 * Beside the dot (left / right), centred under or over it, or beside it and raised or lowered clear
 * of its centre (the diagonals).
 */
function labelSpot(item, [sx, sy]) {
  const gapX = sy ? item.r + 2 : item.r + 4;
  const gapY = sx ? 1 : item.r + 2;

  let x0;
  let tx;
  let anchor;
  if (sx > 0) {
    x0 = item.x + gapX;
    tx = x0;
    anchor = 'start';
  } else if (sx < 0) {
    x0 = item.x - gapX - item.w;
    tx = x0 + item.w;
    anchor = 'end';
  } else {
    x0 = item.x - item.w / 2;
    tx = item.x;
    anchor = 'middle';
  }

  let y0;
  if (sy > 0) y0 = item.y + gapY;
  else if (sy < 0) y0 = item.y - gapY - item.h;
  else y0 = item.y - item.h / 2;

  const box = { x0, x1: x0 + item.w, y0, y1: y0 + item.h };
  // SVG text is placed by its baseline
  const ty = y0 + item.h * 0.8;

  return { box, tx, ty, anchor };
}

// ---- Component ----

/** A new SVG element with these attributes, appended to `parent` if given. */
function svgEl(tag, attrs, parent) {
  const node = document.createElementNS(NS, tag);
  for (const name in attrs) node.setAttribute(name, attrs[name]);
  if (parent) parent.appendChild(node);

  return node;
}

/** An SVG points list, "x,z x,z ...", of the samples that have both. */
function svgPoints(xs, zs) {
  const pairs = [];
  for (let i = 0; i < xs.length; i++) {
    if (xs[i] != null && zs[i] != null) pairs.push(`${xs[i]},${zs[i]}`);
  }

  return pairs.join(' ');
}

// Lines keep their width on screen at any zoom.
const LINE = { fill: 'none', 'vector-effect': 'non-scaling-stroke', 'stroke-linejoin': 'round' };

export function createTrackMap(
  { wrap, svg, panel, backdrop, maxBtn },
  { onHoverX, onCornerClick } = {},
) {
  // layers, bottom to top
  const gTrack = svgEl('g', {}, svg);
  const gLaps = svgEl('g', {}, svg);
  const gCorners = svgEl('g', {}, svg);
  // the cursor dots only show where the cursor is; hovering puts them right on top of a corner
  // dot, so clicks must go through them
  const gDots = svgEl('g', { 'pointer-events': 'none' }, svg);

  // track edges and centre line: {left, right, center}, each {x, z}
  let geometry = null;
  // [{id, color, xs, x, z}]
  let laps = [];
  // the cursor dot of each lap
  let dots = [];
  // the SVG view box
  let vb = [0, 0, 1, 1];
  // while panning: where the drag started, and the view box then
  let drag = null;
  // the last cursor, {lapId: sample index}, to restore it after a redraw
  let lastIdx = null;
  // corner markers: [{i, x, z, r (px), color, label, selected}]
  let corners = [];
  // where the mouse was pressed, to tell a click from a drag
  let downAt = null;
  // {id, levels}: that lap drawn in gain / loss colours, the others dimmed
  let gain = null;
  // whole track in view: refit (not just re-aspect) when the panel resizes
  let showingAll = true;

  /** Width / height of the map on screen. */
  function aspect() {
    const rect = wrap.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) return rect.width / rect.height;

    // hidden or not laid out yet
    return 1.6;
  }

  const pxPerUnit = () => wrap.getBoundingClientRect().width / vb[2] || 1;

  /** The world point under the mouse. */
  function worldAt(e) {
    const rect = wrap.getBoundingClientRect();
    const x = vb[0] + ((e.clientX - rect.left) / rect.width) * vb[2];
    const z = vb[1] + ((e.clientY - rect.top) / rect.height) * vb[3];

    return [x, z];
  }

  /** Show `box` (all: it is the whole track); dots and markers keep their size on screen. */
  function setVB(box, all = false) {
    showingAll = all;
    vb = box;
    svg.setAttribute('viewBox', box.join(' '));

    const dotRadius = DOT_PX / pxPerUnit();
    dots.forEach(dot => dot.setAttribute('r', dotRadius));
    drawCorners();
  }

  /** The whole track (its edges, else the laps), with a margin. */
  function fullBox() {
    const bounds = geometry
      ? boundsOf([geometry.left, geometry.right, geometry.center])
      : boundsOf(laps);
    if (!bounds) return [0, 0, 100, 100];

    const [, , width, height] = bounds;
    const pad = Math.max(width, height) * 0.04 + 10;
    return padBox(bounds, pad);
  }

  /** The track surface, its edges and the start / finish line. */
  function drawTrack() {
    gTrack.innerHTML = '';
    if (!geometry) return;

    const { left, right } = geometry;
    if (!left || !right) return;

    // the surface: along the left edge, then back along the right one
    const rightBack = svgPoints([...right.x].reverse(), [...right.z].reverse());
    const surface = `${svgPoints(left.x, left.z)} ${rightBack}`;
    svgEl('polygon', { points: surface, fill: '#20242b' }, gTrack);

    const edge = side => ({
      ...LINE,
      points: svgPoints(side.x, side.z),
      stroke: '#5a626e',
      'stroke-width': 1,
    });
    svgEl('polyline', edge(left), gTrack);
    svgEl('polyline', edge(right), gTrack);

    const startLine = {
      ...LINE,
      x1: left.x[0],
      y1: left.z[0],
      x2: right.x[0],
      y2: right.z[0],
      stroke: '#eceef1',
      'stroke-width': 2,
    };
    svgEl('line', startLine, gTrack);
  }

  /** The racing lines and their cursor dots; a gain lap in gain colours, the rest dimmed. */
  function drawLaps() {
    gLaps.innerHTML = '';
    gDots.innerHTML = '';

    // only if the gain levels are for the lap's samples
    const painted = gain
      ? laps.find(lap => lap.id === gain.id && gain.levels.length === lap.x.length)
      : null;
    const opacity = painted ? 0.3 : 1;

    for (const lap of laps) {
      if (lap === painted) continue;

      const line = {
        ...LINE,
        points: svgPoints(lap.x, lap.z),
        stroke: lap.color,
        'stroke-width': 1.6,
        'stroke-opacity': opacity,
      };
      svgEl('polyline', line, gLaps);
    }
    if (painted) drawGain(painted, gain.levels);

    dots = laps.map(lap => {
      const dot = {
        fill: lap.color,
        stroke: '#0c0d10',
        'stroke-width': 2,
        'vector-effect': 'non-scaling-stroke',
        cx: lap.x[0],
        cy: lap.z[0],
        visibility: 'hidden',
      };
      return svgEl('circle', dot, gDots);
    });

    setVB(vb, showingAll);
  }

  /**
   * The corner markers and their labels.
   * They keep a constant size on screen, so they are redrawn whenever the view box changes. Labels
   * are placed in screen pixels, then scaled to world units.
   */
  function drawCorners() {
    gCorners.innerHTML = '';
    const unitsPerPx = 1 / pxPerUnit();

    for (const corner of corners) drawCornerDot(corner, unitsPerPx);

    const named = corners.filter(corner => corner.label);
    if (!named.length) return;

    // labels face away from the middle of the named corners
    const sumX = named.reduce((sum, corner) => sum + corner.x, 0);
    const sumZ = named.reduce((sum, corner) => sum + corner.z, 0);
    const centre = [sumX / named.length / unitsPerPx, sumZ / named.length / unitsPerPx];

    // most important first, so it gets the best spot
    const order = [...named].sort(
      (a, b) => b.selected - a.selected || b.strong - a.strong || b.r - a.r,
    );
    const items = order.map(corner => ({
      x: corner.x / unitsPerPx,
      y: corner.z / unitsPerPx,
      r: corner.r,
      // a rough text width: 0.56 em per character
      w: corner.label.length * LABEL_PX * 0.56,
      h: LABEL_PX,
    }));
    const spots = placeLabels(items, centre);

    order.forEach((corner, k) => drawCornerLabel(corner, spots[k], unitsPerPx));
  }

  function drawCornerDot(corner, unitsPerPx) {
    if (corner.selected) {
      const ring = {
        cx: corner.x,
        cy: corner.z,
        r: (corner.r + 3.5) * unitsPerPx,
        fill: 'none',
        stroke: '#eceef1',
        'stroke-width': 1.4,
        'vector-effect': 'non-scaling-stroke',
      };
      svgEl('circle', ring, gCorners);
    }

    const attrs = {
      cx: corner.x,
      cy: corner.z,
      r: corner.r * unitsPerPx,
      fill: corner.color,
      'fill-opacity': 0.9,
      stroke: '#0c0d10',
      'stroke-width': 1,
      'vector-effect': 'non-scaling-stroke',
      class: 'corner-dot',
    };
    const dot = svgEl('circle', attrs, gCorners);
    dot.dataset.i = corner.i;
  }

  function drawCornerLabel(corner, spot, unitsPerPx) {
    const strong = corner.strong || corner.selected ? ' strong' : '';
    const attrs = {
      x: spot.tx * unitsPerPx,
      y: spot.ty * unitsPerPx,
      'text-anchor': spot.anchor,
      'font-size': LABEL_PX * unitsPerPx,
      // the dark halo around the text (CSS paints the stroke under the fill)
      'stroke-width': 3 * unitsPerPx,
      class: `corner-label${strong}`,
    };
    const label = svgEl('text', attrs, gCorners);
    label.textContent = corner.label;
  }

  /** One polyline per run of samples with the same gain level, each joined to the next. */
  function drawGain(lap, levels) {
    const n = lap.x.length;
    let start = 0;
    for (let i = 1; i <= n; i++) {
      if (i < n && levels[i] === levels[start]) continue;

      // end on the first sample of the next run, so the runs join up
      const end = Math.min(i, n - 1);
      const run = {
        ...LINE,
        points: svgPoints(lap.x.slice(start, end + 1), lap.z.slice(start, end + 1)),
        // levels run from -3 to +3
        stroke: GAIN_COLORS[levels[start] + 3],
        'stroke-width': 3,
        'stroke-linecap': 'round',
      };
      svgEl('polyline', run, gLaps);
      start = i;
    }
  }

  function fitAll() {
    setVB(fitBox(fullBox(), aspect()), true);
  }

  /** After a resize: the whole track again if it was in view, else the same view, reshaped. */
  function refit() {
    if (showingAll) fitAll();
    else setVB(fitBox(vb, aspect()));
  }

  // ---- Interaction ----

  /** Zoom in or out around the point under the mouse. */
  function onWheel(e) {
    e.preventDefault();

    const [px, py] = worldAt(e);
    const factor = e.deltaY > 0 ? WHEEL_STEP : 1 / WHEEL_STEP;
    setVB(zoomAt(vb, px, py, factor));
  }

  function onMouseDown(e) {
    downAt = { x: e.clientX, y: e.clientY };
    // pan with the left button, but not from the map buttons or the readout over the map
    if (e.button !== 0 || e.target.closest('button, .ro-float')) return;

    drag = { x: e.clientX, y: e.clientY, vb: vb.slice() };
    wrap.classList.add('dragging');
  }

  function onDragMove(e) {
    if (!drag) return;

    const rect = wrap.getBoundingClientRect();
    const dx = ((e.clientX - drag.x) / rect.width) * vb[2];
    const dy = ((e.clientY - drag.y) / rect.height) * vb[3];
    setVB([drag.vb[0] - dx, drag.vb[1] - dy, vb[2], vb[3]]);
  }

  function onMouseUp() {
    drag = null;
    wrap.classList.remove('dragging');
  }

  function onCornersClick(e) {
    const dot = e.target.closest('.corner-dot');
    if (!dot || !downAt) return;

    // a click, not the end of a drag
    const moved = Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y);
    if (moved <= CLICK_SLOP_PX) onCornerClick?.(Number(dot.dataset.i));
  }

  function onDoubleClick(e) {
    if (!e.target.closest('button, .ro-float')) fitAll();
  }

  /** The map's zoom buttons: data-z is a zoom factor, or 'fit'. */
  function onZoomButton(button) {
    if (button.dataset.z === 'fit') {
      fitAll();
      return;
    }

    const factor = Number(button.dataset.z);
    const centreX = vb[0] + vb[2] / 2;
    const centreY = vb[1] + vb[3] / 2;
    setVB(zoomAt(vb, centreX, centreY, factor));
  }

  /** Hovering near a racing line moves the cursor to the nearest sample. */
  function onHover(e) {
    if (drag || !laps.length || !onHoverX) return;

    const [x, z] = worldAt(e);
    let best = null;
    for (const lap of laps) {
      const near = nearestIndex(lap.x, lap.z, x, z);
      if (near.i >= 0 && (!best || near.d < best.d)) best = { ...near, lap };
    }

    if (best && best.d * pxPerUnit() <= HOVER_PX) onHoverX(best.lap.xs[best.i]);
  }

  // not passive, so preventDefault() can stop the page from scrolling
  wrap.addEventListener('wheel', onWheel, { passive: false });
  wrap.addEventListener('mousedown', onMouseDown);
  window.addEventListener('mousemove', onDragMove);
  window.addEventListener('mouseup', onMouseUp);
  gCorners.addEventListener('click', onCornersClick);
  wrap.addEventListener('dblclick', onDoubleClick);
  wrap.querySelectorAll('.map-ctl button[data-z]').forEach(button => {
    button.addEventListener('click', () => onZoomButton(button));
  });
  svg.addEventListener('mousemove', onHover);

  /** Maximize the map panel (on = true) or put it back. */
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
      laps = plotted.map(lap => ({
        id: lap.id,
        color: lap.color,
        xs: lap.xs,
        x: lap.ch.x,
        z: lap.ch.z,
      }));
      drawLaps();
      if (!geometry) fitAll();
      if (lastIdx) this.setCursor(lastIdx);
    },

    /** Move each lap's dot to its sample in idx ({lapId: sample index}); null hides them. */
    setCursor(idx) {
      lastIdx = idx;
      laps.forEach((lap, k) => {
        const dot = dots[k];
        const i = idx ? idx[lap.id] : null;
        const show = i != null && lap.x[i] != null;

        dot.setAttribute('visibility', show ? 'visible' : 'hidden');
        if (show) {
          dot.setAttribute('cx', lap.x[i]);
          dot.setAttribute('cy', lap.z[i]);
        }
      });
    },

    /**
     * Draw one lap in gain / loss colours ({id, levels} from gainLine.js) and dim the rest.
     * null = every lap in its own colour.
     */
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
