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

// the gain / loss legend runs from losing fast, through level, to gaining fast (see GAIN_COLORS)
const GAIN_GRADIENT = 'linear-gradient(90deg,#e66767,#5a626e,#3fbf6f)';

// What is shown or hidden is remembered in the browser between visits: these state keys, stored
// under STORE + key.
const STORE = 'lapbench.';
const REMEMBERED = ['hiddenPlots', 'cornersOpen', 'cornerMarks', 'cornerSort', 'lineGain'];

/** A remembered choice, or `fallback` when there is none (or it can't be read). */
function remembered(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(STORE + key)) ?? fallback;
  } catch {
    return fallback;
  }
}

const state = createState({
  // the track list and the chosen track + car
  tracks: [],
  selection: null,

  // the selection's laps, the ones ticked for comparison and the chosen reference lap
  laps: [],
  sessions: [],
  ticked: [],
  refId: null,

  // plots and map: x by distance or time, the zoomed x range, the ticked laps' data, the track
  // outline, and the lap whose wheels the Wheel slip chart shows
  mode: 'dist',
  xRange: null,
  lapData: {},
  geometry: null,
  wheelLap: null,

  // the Corners row: its analysis, the analysed lap, what that is compared with, the selected
  // corner
  corners: null,
  cornerLap: null,
  cornerVs: 'ref',
  corner: null,

  // remembered between visits
  hiddenPlots: remembered('hiddenPlots', []),
  cornersOpen: remembered('cornersOpen', true),
  cornerMarks: remembered('cornerMarks', true),
  cornerSort: remembered('cornerSort', 'loss'),
  lineGain: remembered('lineGain', false),
});

state.on(REMEMBERED, current => {
  for (const key of REMEMBERED) {
    try {
      localStorage.setItem(STORE + key, JSON.stringify(current[key]));
    } catch {
      // private mode: just not remembered
    }
  }
});

const colors = new ColorSlots();

// `${lapId}|${refId}` -> {channels, delta}
const dataCache = new Map();

// the components, created once by start()
let plots = null;
let map = null;
let gg = null;

// ---- track and car selectors ----

const trackKey = track => `${track.source}|${track.track}|${track.layout}`;

function trackLabel(track) {
  const name = track.track_name || [track.track, track.layout].filter(Boolean).join(' ');
  const source = track.source_name || track.source;
  return `${name} · ${source}`;
}

/** The entry of `tracks` with the given trackKey(). */
function findTrack(tracks, key) {
  return tracks.find(track => trackKey(track) === key);
}

/** A selection of the track, with the given car or else its first one. */
function selectionFor(track, car) {
  return {
    source: track.source,
    track: track.track,
    layout: track.layout,
    car: car ?? track.cars[0].car,
  };
}

function renderSelectors() {
  const { tracks, selection } = state.get();
  const trackSelect = $('#track');
  const carSelect = $('#car');

  trackSelect.innerHTML = '';
  for (const track of tracks) {
    trackSelect.add(new Option(trackLabel(track), trackKey(track)));
  }
  if (!selection) return;
  trackSelect.value = trackKey(selection);

  const selectedTrack = findTrack(tracks, trackKey(selection));
  const cars = selectedTrack ? selectedTrack.cars : [];
  carSelect.innerHTML = '';
  for (const car of cars) {
    carSelect.add(new Option(car.car_name || car.car, car.car));
  }
  carSelect.value = selection.car;
}

function bindTopBar() {
  $('#track').addEventListener('change', e => {
    const track = findTrack(state.get().tracks, e.target.value);
    state.set({ selection: selectionFor(track) });
    renderSelectors();
  });

  $('#car').addEventListener('change', e => {
    const { selection, tracks } = state.get();
    const track = findTrack(tracks, trackKey(selection));
    state.set({ selection: selectionFor(track, e.target.value) });
  });

  // Distance / Time
  const modeButtons = document.querySelectorAll('#mode button');
  for (const button of modeButtons) {
    button.addEventListener('click', () => {
      for (const other of modeButtons) {
        other.classList.toggle('on', other === button);
      }
      state.set({ mode: button.dataset.m, xRange: null });
    });
  }
}

// ---- loading ----

// the last tracks response, to tell whether a poll brought anything new
let tracksJson = '';

async function refreshTracks() {
  const tracks = await getTracks();
  const json = JSON.stringify(tracks);

  // unchanged: don't rebuild the selectors under the user
  if (json === tracksJson) return;
  tracksJson = json;

  // no laps recorded yet: the empty state instead of the app
  const empty = tracks.length === 0;
  const main = $('#main');
  const wasHidden = main.hidden;
  $('#empty').hidden = !empty;
  main.hidden = empty;

  // the map can't fit the track while it is hidden, so fit it again once it shows
  if (wasHidden && !empty) map?.refit();

  // keep the selection while its track is still there, else switch to the first track
  let { selection } = state.get();
  const stillThere = selection && tracks.some(track => trackKey(track) === trackKey(selection));
  if (!empty && !stillThere) selection = selectionFor(tracks[0]);

  const patch = { tracks };
  if (selection !== state.get().selection) patch.selection = selection;
  state.set(patch);

  renderSelectors();
}

/** Load the selection's laps. initial: a new selection, so tick its default laps; else a poll. */
async function loadLaps(initial) {
  const { selection } = state.get();
  if (!selection) return;

  const body = await getLaps(selection);

  // not found, or the user has moved on to another selection meanwhile
  if (!body || state.get().selection !== selection) return;

  if (initial) {
    for (const id of state.get().ticked) colors.release(id);

    // a lap only stays ticked if it gets a colour
    const ticked = defaultTicks(body.laps).filter(id => colors.assign(id));

    state.set({ laps: body.laps, sessions: body.sessions, ticked, refId: null, xRange: null });
    return;
  }

  // a poll: nothing to do unless the lap list changed
  if (JSON.stringify(body.laps) === JSON.stringify(state.get().laps)) return;

  // untick laps whose files were deleted, freeing their colours
  const known = new Set(body.laps.map(lap => lap.id));
  const oldTicked = state.get().ticked;
  const ticked = oldTicked.filter(id => known.has(id));
  for (const id of oldTicked) {
    if (!known.has(id)) colors.release(id);
  }

  const patch = { laps: body.laps, sessions: body.sessions };
  if (ticked.length !== oldTicked.length) patch.ticked = ticked;
  state.set(patch);
}

/** Load each ticked lap's channels and delta to the reference, from the cache when possible. */
async function loadLapData() {
  const { laps, ticked, refId } = state.get();
  const ref = pickReference(laps, ticked, refId);

  const entries = await Promise.all(
    ticked.map(async id => {
      const key = `${id}|${ref}`;
      if (!dataCache.has(key)) {
        dataCache.set(key, await getLapData(id, ref));
      }
      return [id, dataCache.get(key)];
    }),
  );

  // a newer request superseded this one
  const now = state.get();
  if (now.ticked !== ticked || now.refId !== refId) return;

  // laps whose data wasn't found are left out
  const found = entries.filter(([, data]) => data);
  state.set({ lapData: Object.fromEntries(found) });
}

// ---- plots, map and readouts ----

/** Move every readout to x (metres or seconds, depending on the mode). */
function showCursor(x) {
  const plotted = plots.laps();
  const idx = Object.fromEntries(plotted.map(lap => [lap.id, bsearchNearest(lap.xs, x)]));
  const anyPlotted = plotted.length > 0;

  renderReadout([$('#ro'), $('#ro-max')], plotted, anyPlotted ? idx : null);
  $('#ro-x').textContent = anyPlotted ? fmtCursorX(x, state.get().mode) : '';
  app.onCursor?.(x, idx, plotted);
}

function bindMap() {
  const elements = {
    wrap: $('#mapwrap'),
    svg: $('#map'),
    panel: $('#map-panel'),
    backdrop: $('#backdrop'),
    maxBtn: $('#maxbtn'),
  };
  map = createTrackMap(elements, {
    // hovering the map moves the readouts and every plot's cursor
    onHoverX: x => {
      showCursor(x);
      plots.setCursorX(x);
    },
    onCornerClick: i => selectCorner(i),
  });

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

    // ignore a late answer for a selection the user has since left
    if (state.get().selection === selection) map.setGeometry(geometry);
  });
}

/** The plots' zoom as an xRange: null when it covers (all but a hair of) the whole lap. */
function zoomedRange(lo, hi, full) {
  const fullWidth = full[1] - full[0];
  if (hi - lo >= fullWidth * 0.999) return null;

  return [lo, hi];
}

/** Show or hide one chart, or all / none of them, from a chip above the plots. */
function onPlotToggleClick(e) {
  const setButton = e.target.closest('button[data-set]');
  if (setButton) {
    if (!setButton.disabled) {
      const toggles = plotToggles(plots.laps());
      state.set({ hiddenPlots: hiddenFor(setButton.dataset.set, toggles) });
    }
    return;
  }

  const chip = e.target.closest('button[data-k]');
  if (!chip) return;

  const key = chip.dataset.k;
  const { hiddenPlots } = state.get();
  if (hiddenPlots.includes(key)) {
    state.set({ hiddenPlots: hiddenPlots.filter(k => k !== key) });
  } else {
    state.set({ hiddenPlots: [...hiddenPlots, key] });
  }
}

function bindPlots() {
  plots = createPlots($('#plots'), state, colors, {
    onCursor: showCursor,
    onRange: (lo, hi, full) => state.set({ xRange: zoomedRange(lo, hi, full) }),
  });

  function rebuild() {
    plots.rebuild();
    const plotted = plots.laps();

    map.setLaps(plotted);
    map.setCursor(null);
    gg.setLaps(plotted, state.get().xRange);

    // setLaps shows the G-G circle whenever there is G data, even if the user has hidden it
    if (state.get().hiddenPlots.includes('gg')) $('#gg').hidden = true;

    renderPlotToggles();
    renderGainLine();
    renderReadout([$('#ro'), $('#ro-max')], plotted, null);
    $('#ro-x').textContent = '';

    // a rebuild starts fully zoomed out
    const { corner } = state.get();
    if (corner != null) zoomToCorner(corner);
  }

  state.on(['lapData', 'mode', 'wheelLap', 'hiddenPlots'], rebuild);
  $('#plot-toggles').addEventListener('click', onPlotToggleClick);
  $('#reset').addEventListener('click', () => plots.resetZoom());

  // resize the plots once the window has stopped changing size
  let resizeTimer;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => plots.resize(), 120);
  });

  rebuild();
}

function renderPlotToggles() {
  const hidden = state.get().hiddenPlots;
  const toggles = plotToggles(plots.laps());
  const container = $('#plot-toggles');
  if (!toggles.length) {
    container.innerHTML = '';
    return;
  }

  const shownCount = toggles.filter(toggle => !hidden.includes(toggle.k)).length;
  const allDisabled = shownCount === toggles.length ? 'disabled' : '';
  const noneDisabled = shownCount === 0 ? 'disabled' : '';
  const allOrNone =
    '<span class="ptog-set">' +
    `<button data-set="all" ${allDisabled} title="Show every chart">All</button>` +
    `<button data-set="none" ${noneDisabled} title="Hide every chart">None</button>` +
    '</span>';

  const chips = toggles.map(toggle => plotChipHtml(toggle, hidden.includes(toggle.k)));
  container.innerHTML = allOrNone + chips.join('');
}

/** One chart's show / hide chip; off: the chart is hidden. */
function plotChipHtml(toggle, off) {
  const name = escapeHtml(toggle.name);
  const cls = off ? 'off' : '';
  const action = off ? 'Show' : 'Hide';
  const attrs = `data-k="${toggle.k}" class="${cls}" aria-pressed="${!off}"`;
  return `<button ${attrs} title="${action} ${name}">${name}</button>`;
}

// ---- Corners row ----

// counts loadCorners() calls, so that only the newest answer is used
let cornersReq = 0;

async function loadCorners() {
  const { selection } = state.get();
  if (!selection) return;

  cornersReq += 1;
  const req = cornersReq;
  const body = await getCorners(selection).catch(() => null);
  if (req !== cornersReq || state.get().selection !== selection) return;

  // no analysis for the track (not found, or it failed): an empty one
  const corners = body ?? {
    kind: 'none',
    corners: [],
    laps: {},
    best: [],
    theoretical_best: null,
    best_lap: null,
  };
  state.set({ corners });
}

/** The reference lap's id: the chosen one if it is ticked, else picked from the ticked laps. */
function referenceId() {
  const { laps, ticked, refId } = state.get();
  return pickReference(laps, ticked, refId);
}

/** The lap the Corners row analyses (and the gain / loss line colours). */
function cornerLapId() {
  const { laps, ticked, cornerLap } = state.get();
  return pickCornerLap(laps, ticked, referenceId(), cornerLap);
}

/**
 * Zoom the plots (and with them the map) to a corner; in Time mode via the analysed lap's clock.
 */
function zoomToCorner(i) {
  const { corners, mode, lapData } = state.get();
  const corner = corners?.corners[i];
  if (!corner) return;

  // a little track either side: a tenth of the corner's length, at most 40 m
  const pad = Math.min(40, (corner.end - corner.start) * 0.1);
  let lo = corner.start - pad;
  let hi = corner.end + pad;

  if (mode === 'time') {
    const channels = lapData[cornerLapId()]?.channels;
    if (!channels) return;

    // when the analysed lap passed those distances
    const timeAt = dist => channels.time[bsearchNearest(channels.dist, dist)];
    lo = timeAt(lo);
    hi = timeAt(hi);
  }

  plots.setRange(lo, hi);
}

/** Select a corner and zoom to it; choosing the selected corner again unselects it. */
function selectCorner(i) {
  const again = state.get().corner === i;
  if (again) {
    state.set({ corner: null });
    plots.resetZoom();
  } else {
    state.set({ corner: i });
    zoomToCorner(i);
  }
}

/** Tick a lap for comparison, if there is room (and a colour) for it. */
function tickLap(id) {
  const { ticked } = state.get();
  if (ticked.includes(id) || ticked.length >= MAX_TICKED) return;
  if (!colors.assign(id)) return;

  state.set({ ticked: [...ticked, id] });
}

/** Flip a true / false setting. */
function toggleSetting(key) {
  state.set({ [key]: !state.get()[key] });
}

function renderCorners() {
  const current = state.get();
  const { cornersOpen, cornerMarks } = current;

  const panel = $('#corners-panel');
  panel.classList.toggle('folded', !cornersOpen);
  $('#corners-panel .corners-body').hidden = !cornersOpen;

  const fold = $('#corners-fold');
  fold.setAttribute('aria-expanded', String(cornersOpen));
  fold.title = cornersOpen ? 'Collapse the Corners panel' : 'Expand the Corners panel';

  const marks = $('#marksbtn');
  marks.classList.toggle('on', cornerMarks);
  marks.title = cornerMarks ? 'Hide the corner markers' : 'Show the corner markers';

  const model = cornerModel(current, id => colors.colorOf(id), referenceId());

  // replacing the list would scroll it back to the top, so carry its scroll position over
  const scrollTop = $('#corner-list .cl-scroll')?.scrollTop ?? 0;
  $('#corner-ctl').innerHTML = cornerControlsHtml(model);
  $('#corner-theo').innerHTML = cornerTheoHtml(model);
  $('#corner-list').innerHTML = cornerListHtml(model);
  const list = $('#corner-list .cl-scroll');
  if (list) list.scrollTop = scrollTop;

  $('#corner-card').innerHTML = cornerCardHtml(model);

  const showMarkers = !model.empty && cornerMarks;
  map.setCorners(showMarkers ? markers(model.rows, current.corner) : []);
}

function bindCorners() {
  const controls = $('#corner-ctl');

  // the analysed lap
  controls.addEventListener('change', e => {
    if (e.target.id === 'corner-lap') state.set({ cornerLap: e.target.value });
  });

  // compare with the reference lap or with the best of each corner
  controls.addEventListener('click', e => {
    const button = e.target.closest('#corner-vs button');
    if (!button || button.disabled) return;

    const vs = button.dataset.vs;
    const patch = { cornerVs: vs };

    // the reference can't be compared with itself: go back to the default analysed lap
    if (vs === 'ref' && state.get().cornerLap === referenceId()) patch.cornerLap = null;

    state.set(patch);
  });

  $('#corner-list').addEventListener('click', e => {
    const sortHeader = e.target.closest('th[data-sort]');
    if (sortHeader) {
      state.set({ cornerSort: sortHeader.dataset.sort });
      return;
    }

    const row = e.target.closest('tr.corner');
    if (row) selectCorner(Number(row.dataset.i));
  });

  // the card's buttons tick another lap to compare with
  $('#corner-card').addEventListener('click', e => {
    const button = e.target.closest('[data-tick]');
    if (button && !button.disabled) tickLap(button.dataset.tick);
  });

  $('#corners-fold').addEventListener('click', () => toggleSetting('cornersOpen'));
  $('#marksbtn').addEventListener('click', () => toggleSetting('cornerMarks'));
  $('#gainbtn').addEventListener('click', () => toggleSetting('lineGain'));

  state.on(['lineGain', 'cornerLap', 'cornerVs', 'refId', 'ticked'], renderGainLine);

  // another track or car starts the Corners row afresh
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

/**
 * The analysed lap's line in gain / loss colours against the reference (the Delta plot's
 * comparison).
 */
function renderGainLine() {
  const { lineGain } = state.get();
  const plotted = plots.laps();
  const analysedId = cornerLapId();
  const ref = plotted.find(lap => lap.isRef);
  const lap = plotted.find(other => other.id === analysedId && !other.isRef && other.delta);

  const button = $('#gainbtn');
  const legend = $('#gain-legend');
  button.classList.toggle('on', Boolean(lineGain && lap && ref));

  if (!lap || !ref) {
    button.title = 'Colour the line by time gained / lost (tick a second lap)';
    map.setGain(null);
    legend.hidden = true;
    return;
  }

  const lapName = lapLabel(lap.meta, false);
  const refName = lapLabel(ref.meta, false);
  const names = `${lapName} vs ${refName}`;

  if (!lineGain) {
    button.title = `Colour ${names} by time gained / lost`;
    map.setGain(null);
    legend.hidden = true;
    return;
  }

  button.title = 'Plain lap colours';

  const rate = gainRate(lap.ch.dist, lap.delta);
  const levels = gainLevels(rate, rateScale(rate));
  map.setGain({ id: lap.id, levels });

  legend.innerHTML =
    '<span>losing</span>' +
    `<i style="background:${GAIN_GRADIENT}"></i>` +
    '<span>gaining</span>' +
    `<span class="vs">${escapeHtml(names)}</span>`;
  legend.hidden = false;
}

// ---- start ----

export const app = {
  state,
  colors,
  showCursor,
  get plots() {
    return plots;
  },

  // called with (x, idx, plotted) on every cursor move; bindMap() sets it
  onCursor: null,
};

/** Pick up newly recorded tracks and laps. */
async function poll() {
  try {
    await refreshTracks();
    await loadLaps(false);
  } catch (err) {
    console.warn('poll failed', err);
  }
}

async function start() {
  bindTopBar();
  bindLapsPanel($('#laps tbody'), state, colors);
  bindMap();
  bindPlots();
  bindCorners();
  state.on('selection', () => loadLaps(true));
  state.on(['ticked', 'refId'], loadLapData);

  await refreshTracks();
  setInterval(poll, POLL_MS);
}

start().catch(err => console.error(err));
