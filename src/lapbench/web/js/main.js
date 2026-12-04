// Wiring: track/car selectors, lap list, corners, lap data loading, polling, empty state.

import { getCorners, getGeometry, getLapData, getLaps, getTracks } from './api.js';
import { ColorSlots } from './colors.js';
import {
  cornerCardHtml,
  cornerControlsHtml,
  cornerListHtml,
  cornerModel,
  cornerTheoHtml,
  markers,
  pickCornerLap,
} from './corners.js';
import { gainLevels, gainRate, rateScale } from './gainLine.js';
import { createGG } from './ggCircle.js';
import { bindLapsPanel, defaultTicks, MAX_TICKED, pickReference } from './lapsPanel.js';
import { createPlots, hiddenFor, plotToggles } from './plots.js';
import { fmtCursorX, lapLabel, renderReadout } from './readout.js';
import { createState } from './state.js';
import { createTrackMap } from './trackMap.js';
import { bsearchNearest, escapeHtml } from './util.js';

const POLL_MS = 5000;
const $ = sel => document.querySelector(sel);

// what is shown or hidden is remembered in the browser between visits
const STORE = 'lapbench.';
const remembered = (key, fallback) => {
  try {
    return JSON.parse(localStorage.getItem(STORE + key)) ?? fallback;
  } catch {
    return fallback;
  }
};

const state = createState({
  tracks: [],
  selection: null,
  laps: [],
  sessions: [],
  ticked: [],
  refId: null,
  mode: 'dist',
  xRange: null,
  lapData: {},
  geometry: null,
  wheelLap: null,
  corners: null,
  cornerLap: null,
  cornerVs: 'ref',
  corner: null, // the Corners row
  hiddenPlots: remembered('hiddenPlots', []),
  cornersOpen: remembered('cornersOpen', true),
  cornerMarks: remembered('cornerMarks', true),
  cornerSort: remembered('cornerSort', 'loss'),
  lineGain: remembered('lineGain', false),
});
const REMEMBERED = ['hiddenPlots', 'cornersOpen', 'cornerMarks', 'cornerSort', 'lineGain'];
state.on(REMEMBERED, s => {
  for (const k of REMEMBERED) {
    try {
      localStorage.setItem(STORE + k, JSON.stringify(s[k]));
    } catch {
      /* private mode: just not remembered */
    }
  }
});
const colors = new ColorSlots();
const dataCache = new Map(); // `${id}|${ref}` -> {channels, delta}

const trackKey = t => `${t.source}|${t.track}|${t.layout}`;
const trackLabel = t =>
  `${t.track_name || [t.track, t.layout].filter(Boolean).join(' ')} · ${t.source_name || t.source}`;

function renderSelectors() {
  const { tracks, selection } = state.get();
  const trackSel = $('#track'),
    carSel = $('#car');
  trackSel.innerHTML = '';
  for (const t of tracks) trackSel.add(new Option(trackLabel(t), trackKey(t)));
  if (!selection) return;
  trackSel.value = trackKey(selection);
  const track = tracks.find(t => trackKey(t) === trackKey(selection));
  carSel.innerHTML = '';
  for (const c of track ? track.cars : []) carSel.add(new Option(c.car_name || c.car, c.car));
  carSel.value = selection.car;
}

function selectionFor(track, car) {
  return {
    source: track.source,
    track: track.track,
    layout: track.layout,
    car: car ?? track.cars[0].car,
  };
}

let tracksJson = '';
async function refreshTracks() {
  const tracks = await getTracks();
  const json = JSON.stringify(tracks);
  if (json === tracksJson) return; // unchanged: don't rebuild selectors under the user
  tracksJson = json;
  const empty = tracks.length === 0;
  $('#empty').hidden = !empty;
  const wasHidden = $('#main').hidden;
  $('#main').hidden = empty;
  if (wasHidden && !empty) map?.refit();
  let { selection } = state.get();
  const stillThere = selection && tracks.some(t => trackKey(t) === trackKey(selection));
  if (!empty && !stillThere) selection = selectionFor(tracks[0]);
  state.set({ tracks, ...(selection !== state.get().selection ? { selection } : {}) });
  renderSelectors();
}

async function loadLaps(initial) {
  const { selection } = state.get();
  if (!selection) return;
  const body = await getLaps(selection);
  if (!body || state.get().selection !== selection) return;
  if (initial) {
    for (const id of state.get().ticked) colors.release(id);
    const ticked = defaultTicks(body.laps).filter(id => colors.assign(id));
    state.set({ laps: body.laps, sessions: body.sessions, ticked, refId: null, xRange: null });
  } else if (JSON.stringify(body.laps) !== JSON.stringify(state.get().laps)) {
    const known = new Set(body.laps.map(l => l.id));
    const old = state.get().ticked;
    const ticked = old.filter(id => known.has(id));
    old.filter(id => !known.has(id)).forEach(id => colors.release(id)); // lap file deleted
    state.set({
      laps: body.laps,
      sessions: body.sessions,
      ...(ticked.length !== old.length ? { ticked } : {}),
    });
  }
}

async function loadLapData() {
  const { laps, ticked, refId } = state.get();
  const ref = pickReference(laps, ticked, refId);
  const entries = await Promise.all(
    ticked.map(async id => {
      const key = `${id}|${ref}`;
      if (!dataCache.has(key)) dataCache.set(key, await getLapData(id, ref));
      return [id, dataCache.get(key)];
    }),
  );
  const now = state.get();
  if (now.ticked !== ticked || now.refId !== refId) return; // a newer request superseded this one
  state.set({ lapData: Object.fromEntries(entries.filter(([, d]) => d)) });
}

function bindTopBar() {
  $('#track').addEventListener('change', e => {
    const track = state.get().tracks.find(t => trackKey(t) === e.target.value);
    state.set({ selection: selectionFor(track) });
    renderSelectors();
  });
  $('#car').addEventListener('change', e => {
    const { selection, tracks } = state.get();
    const track = tracks.find(t => trackKey(t) === trackKey(selection));
    state.set({ selection: selectionFor(track, e.target.value) });
  });
  document.querySelectorAll('#mode button').forEach(b =>
    b.addEventListener('click', () => {
      document.querySelectorAll('#mode button').forEach(o => o.classList.toggle('on', o === b));
      state.set({ mode: b.dataset.m, xRange: null });
    }),
  );
}

let plots = null;
let map = null;
let gg = null;

/** Move every readout to x (metres or seconds, depending on the mode). */
function showCursor(x) {
  const plotted = plots.laps();
  const idx = Object.fromEntries(plotted.map(l => [l.id, bsearchNearest(l.xs, x)]));
  renderReadout([$('#ro'), $('#ro-max')], plotted, plotted.length ? idx : null);
  $('#ro-x').textContent = plotted.length ? fmtCursorX(x, state.get().mode) : '';
  app.onCursor?.(x, idx, plotted);
}

function bindMap() {
  map = createTrackMap(
    {
      wrap: $('#mapwrap'),
      svg: $('#map'),
      panel: $('#map-panel'),
      backdrop: $('#backdrop'),
      maxBtn: $('#maxbtn'),
    },
    {
      onHoverX: x => {
        showCursor(x);
        plots.setCursorX(x);
      },
      onCornerClick: i => selectCorner(i),
    },
  );
  gg = createGG($('#gg'));
  app.onCursor = (x, idx) => {
    map.setCursor(idx);
    gg.setCursor(idx);
  };
  state.on('xRange', ({ xRange }) => {
    if (xRange) map.fitRange(...xRange);
    else map.fitAll();
    gg.setRange(xRange);
  });
  state.on('selection', async ({ selection }) => {
    const geometry = await getGeometry(selection).catch(() => null);
    if (state.get().selection === selection) map.setGeometry(geometry);
  });
}

function bindPlots() {
  plots = createPlots($('#plots'), state, colors, {
    onCursor: showCursor,
    onRange: (lo, hi, full) =>
      state.set({ xRange: hi - lo >= (full[1] - full[0]) * 0.999 ? null : [lo, hi] }),
  });
  const rebuild = () => {
    plots.rebuild();
    map.setLaps(plots.laps());
    map.setCursor(null);
    gg.setLaps(plots.laps(), state.get().xRange);
    if (state.get().hiddenPlots.includes('gg')) $('#gg').hidden = true;
    renderPlotToggles();
    renderGainLine();
    renderReadout([$('#ro'), $('#ro-max')], plots.laps(), null);
    $('#ro-x').textContent = '';
    if (state.get().corner != null) zoomToCorner(state.get().corner); // a rebuild starts fully zoomed out
  };
  state.on(['lapData', 'mode', 'wheelLap', 'hiddenPlots'], rebuild);
  $('#plot-toggles').addEventListener('click', e => {
    const set = e.target.closest('button[data-set]');
    if (set) {
      if (!set.disabled)
        state.set({ hiddenPlots: hiddenFor(set.dataset.set, plotToggles(plots.laps())) });
      return;
    }
    const b = e.target.closest('button[data-k]');
    if (!b) return;
    const { hiddenPlots } = state.get();
    state.set({
      hiddenPlots: hiddenPlots.includes(b.dataset.k)
        ? hiddenPlots.filter(k => k !== b.dataset.k)
        : [...hiddenPlots, b.dataset.k],
    });
  });
  $('#reset').addEventListener('click', () => plots.resetZoom());
  let timer;
  window.addEventListener('resize', () => {
    clearTimeout(timer);
    timer = setTimeout(() => plots.resize(), 120);
  });
  rebuild();
}

// ---- Corners row ----

let cornersReq = 0;
async function loadCorners() {
  const { selection } = state.get();
  if (!selection) return;
  const req = ++cornersReq;
  const body = await getCorners(selection).catch(() => null);
  if (req !== cornersReq || state.get().selection !== selection) return;
  state.set({
    corners: body ?? {
      kind: 'none',
      corners: [],
      laps: {},
      best: [],
      theoretical_best: null,
      best_lap: null,
    },
  });
}

function cornerLapId() {
  const { laps, ticked, refId, cornerLap } = state.get();
  return pickCornerLap(laps, ticked, pickReference(laps, ticked, refId), cornerLap);
}

/** Zoom the plots (and with them the map) to a corner; in Time mode via the analysed lap's clock. */
function zoomToCorner(i) {
  const { corners, mode, lapData } = state.get();
  const c = corners?.corners[i];
  if (!c) return;
  const pad = Math.min(40, (c.end - c.start) * 0.1);
  let lo = c.start - pad,
    hi = c.end + pad;
  if (mode === 'time') {
    const ch = lapData[cornerLapId()]?.channels;
    if (!ch) return;
    [lo, hi] = [lo, hi].map(d => ch.time[bsearchNearest(ch.dist, d)]);
  }
  plots.setRange(lo, hi);
}

function selectCorner(i) {
  const again = state.get().corner === i;
  state.set({ corner: again ? null : i });
  if (again) plots.resetZoom();
  else zoomToCorner(i);
}

function tickLap(id) {
  const { ticked } = state.get();
  if (ticked.includes(id) || ticked.length >= MAX_TICKED || !colors.assign(id)) return;
  state.set({ ticked: [...ticked, id] });
}

function renderCorners() {
  const s = state.get();
  $('#corners-panel').classList.toggle('folded', !s.cornersOpen);
  $('#corners-panel .corners-body').hidden = !s.cornersOpen;
  const fold = $('#corners-fold');
  fold.setAttribute('aria-expanded', String(s.cornersOpen));
  fold.title = s.cornersOpen ? 'Collapse the Corners panel' : 'Expand the Corners panel';
  const marks = $('#marksbtn');
  marks.classList.toggle('on', s.cornerMarks);
  marks.title = s.cornerMarks ? 'Hide the corner markers' : 'Show the corner markers';
  const m = cornerModel(s, id => colors.colorOf(id), pickReference(s.laps, s.ticked, s.refId));
  const scroll = $('#corner-list .cl-scroll')?.scrollTop ?? 0;
  $('#corner-ctl').innerHTML = cornerControlsHtml(m);
  $('#corner-theo').innerHTML = cornerTheoHtml(m);
  $('#corner-list').innerHTML = cornerListHtml(m);
  const list = $('#corner-list .cl-scroll');
  if (list) list.scrollTop = scroll;
  $('#corner-card').innerHTML = cornerCardHtml(m);
  map.setCorners(m.empty || !s.cornerMarks ? [] : markers(m.rows, s.corner));
}

function bindCorners() {
  const ctl = $('#corner-ctl');
  ctl.addEventListener('change', e => {
    if (e.target.id === 'corner-lap') state.set({ cornerLap: e.target.value });
  });
  ctl.addEventListener('click', e => {
    const vs = e.target.closest('#corner-vs button');
    if (!vs || vs.disabled) return;
    const { laps, ticked, refId, cornerLap } = state.get();
    const toRefOwnLap = vs.dataset.vs === 'ref' && cornerLap === pickReference(laps, ticked, refId);
    state.set({ cornerVs: vs.dataset.vs, ...(toRefOwnLap ? { cornerLap: null } : {}) });
  });
  $('#corner-list').addEventListener('click', e => {
    const sort = e.target.closest('th[data-sort]');
    if (sort) {
      state.set({ cornerSort: sort.dataset.sort });
      return;
    }
    const row = e.target.closest('tr.corner');
    if (row) selectCorner(Number(row.dataset.i));
  });
  $('#corner-card').addEventListener('click', e => {
    const b = e.target.closest('[data-tick]');
    if (b && !b.disabled) tickLap(b.dataset.tick);
  });
  $('#corners-fold').addEventListener('click', () =>
    state.set({ cornersOpen: !state.get().cornersOpen }),
  );
  $('#marksbtn').addEventListener('click', () =>
    state.set({ cornerMarks: !state.get().cornerMarks }),
  );
  $('#gainbtn').addEventListener('click', () => state.set({ lineGain: !state.get().lineGain }));
  state.on(['lineGain', 'cornerLap', 'cornerVs', 'refId', 'ticked'], renderGainLine);
  state.on('selection', () => state.set({ corners: null, corner: null, cornerLap: null }));
  state.on('laps', loadCorners);
  state.on(
    [
      'corners',
      'ticked',
      'refId',
      'cornerLap',
      'cornerVs',
      'corner',
      'laps',
      'cornersOpen',
      'cornerMarks',
      'cornerSort',
    ],
    renderCorners,
  );
}

/** The analysed lap's line in gain / loss colours against the reference (the Delta plot's comparison). */
function renderGainLine() {
  const s = state.get();
  const plotted = plots.laps();
  const ref = plotted.find(l => l.isRef);
  const lap = plotted.find(l => l.id === cornerLapId() && !l.isRef && l.delta);
  const btn = $('#gainbtn'),
    legend = $('#gain-legend');
  btn.classList.toggle('on', Boolean(s.lineGain && lap && ref));
  if (!lap || !ref) {
    btn.title = 'Colour the line by time gained / lost (tick a second lap)';
    map.setGain(null);
    legend.hidden = true;
    return;
  }
  const names = `${lapLabel(lap.meta, false)} vs ${lapLabel(ref.meta, false)}`;
  btn.title = s.lineGain ? 'Plain lap colours' : `Colour ${names} by time gained / lost`;
  if (!s.lineGain) {
    map.setGain(null);
    legend.hidden = true;
    return;
  }
  const rate = gainRate(lap.ch.dist, lap.delta);
  map.setGain({ id: lap.id, levels: gainLevels(rate, rateScale(rate)) });
  legend.innerHTML =
    '<span>losing</span><i style="background:linear-gradient(90deg,#e66767,#5a626e,#3fbf6f)"></i>' +
    `<span>gaining</span><span class="vs">${escapeHtml(names)}</span>`;
  legend.hidden = false;
}

function renderPlotToggles() {
  const hidden = state.get().hiddenPlots;
  const toggles = plotToggles(plots.laps());
  if (!toggles.length) {
    $('#plot-toggles').innerHTML = '';
    return;
  }
  const shown = toggles.filter(t => !hidden.includes(t.k)).length;
  $('#plot-toggles').innerHTML =
    `<span class="ptog-set">` +
    `<button data-set="all" ${shown === toggles.length ? 'disabled' : ''} title="Show every chart">All</button>` +
    `<button data-set="none" ${shown === 0 ? 'disabled' : ''} title="Hide every chart">None</button></span>` +
    toggles
      .map(t => {
        const off = hidden.includes(t.k);
        return `<button data-k="${t.k}" class="${off ? 'off' : ''}" aria-pressed="${!off}" title="${off ? 'Show' : 'Hide'} ${escapeHtml(t.name)}">${escapeHtml(t.name)}</button>`;
      })
      .join('');
}

export const app = {
  state,
  colors,
  showCursor,
  get plots() {
    return plots;
  },
  onCursor: null,
};

async function start() {
  bindTopBar();
  bindLapsPanel($('#laps tbody'), state, colors);
  bindMap();
  bindPlots();
  bindCorners();
  state.on('selection', () => loadLaps(true));
  state.on(['ticked', 'refId'], loadLapData);
  await refreshTracks();
  setInterval(async () => {
    try {
      await refreshTracks();
      await loadLaps(false);
    } catch (err) {
      console.warn('poll failed', err);
    }
  }, POLL_MS);
}

start().catch(err => console.error(err));
