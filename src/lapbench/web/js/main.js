// Wiring: track/car selectors, lap list, lap data loading, polling, empty state.

import { getGeometry, getLapData, getLaps, getTracks } from './api.js';
import { ColorSlots } from './colors.js';
import { createGG } from './ggCircle.js';
import { bindLapsPanel, defaultTicks, pickReference } from './lapsPanel.js';
import { createPlots } from './plots.js';
import { fmtCursorX, renderReadout } from './readout.js';
import { createState } from './state.js';
import { createTrackMap } from './trackMap.js';
import { bsearchNearest } from './util.js';

const POLL_MS = 5000;
const $ = sel => document.querySelector(sel);

const state = createState({
  tracks: [], selection: null, laps: [], sessions: [], ticked: [], refId: null,
  mode: 'dist', xRange: null, lapData: {}, geometry: null, wheelLap: null,
});
const colors = new ColorSlots();
const dataCache = new Map();          // `${id}|${ref}` -> {channels, delta}

const trackKey = t => `${t.source}|${t.track}|${t.layout}`;
const trackLabel = t => `${t.track_name || [t.track, t.layout].filter(Boolean).join(' ')} · ${t.source_name || t.source}`;

function renderSelectors() {
  const { tracks, selection } = state.get();
  const trackSel = $('#track'), carSel = $('#car');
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
  return { source: track.source, track: track.track, layout: track.layout, car: car ?? track.cars[0].car };
}

let tracksJson = '';
async function refreshTracks() {
  const tracks = await getTracks();
  const json = JSON.stringify(tracks);
  if (json === tracksJson) return;          // unchanged: don't rebuild selectors under the user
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
    old.filter(id => !known.has(id)).forEach(id => colors.release(id));   // lap file deleted
    state.set({ laps: body.laps, sessions: body.sessions, ...(ticked.length !== old.length ? { ticked } : {}) });
  }
}

async function loadLapData() {
  const { laps, ticked, refId } = state.get();
  const ref = pickReference(laps, ticked, refId);
  const entries = await Promise.all(ticked.map(async id => {
    const key = `${id}|${ref}`;
    if (!dataCache.has(key)) dataCache.set(key, await getLapData(id, ref));
    return [id, dataCache.get(key)];
  }));
  const now = state.get();
  if (now.ticked !== ticked || now.refId !== refId) return;      // a newer request superseded this one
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
  document.querySelectorAll('#mode button').forEach(b => b.addEventListener('click', () => {
    document.querySelectorAll('#mode button').forEach(o => o.classList.toggle('on', o === b));
    state.set({ mode: b.dataset.m, xRange: null });
  }));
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
    { wrap: $('#mapwrap'), svg: $('#map'), panel: $('#map-panel'), backdrop: $('#backdrop'), maxBtn: $('#maxbtn') },
    { onHoverX: x => { showCursor(x); plots.setCursorX(x); } },
  );
  gg = createGG($('#gg'));
  app.onCursor = (x, idx) => { map.setCursor(idx); gg.setCursor(idx); };
  state.on('xRange', ({ xRange }) => {
    if (xRange) map.fitRange(...xRange); else map.fitAll();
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
    onRange: (lo, hi, full) => state.set({ xRange: hi - lo >= (full[1] - full[0]) * 0.999 ? null : [lo, hi] }),
  });
  const rebuild = () => {
    plots.rebuild();
    map.setLaps(plots.laps());
    map.setCursor(null);
    gg.setLaps(plots.laps(), state.get().xRange);
    renderReadout([$('#ro'), $('#ro-max')], plots.laps(), null);
    $('#ro-x').textContent = '';
  };
  state.on(['lapData', 'mode', 'wheelLap'], rebuild);
  $('#reset').addEventListener('click', () => plots.resetZoom());
  let timer;
  window.addEventListener('resize', () => { clearTimeout(timer); timer = setTimeout(() => plots.resize(), 120); });
  rebuild();
}

export const app = { state, colors, showCursor, get plots() { return plots; }, onCursor: null };

async function start() {
  bindTopBar();
  bindLapsPanel($('#laps tbody'), state, colors);
  bindMap();
  bindPlots();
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
