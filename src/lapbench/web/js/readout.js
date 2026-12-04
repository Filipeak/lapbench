// The "At cursor" readout: one column per plotted lap, big numbers for speed and gear.

import { escapeHtml, fmtDelta, fmtSessionHeader } from './util.js';

// below this car speed (km/h) wheel slip is not shown: dividing by a near-zero speed is noise
const SLIP_MIN_KMH = 10;
const WHEELS = ['wheel_fl', 'wheel_fr', 'wheel_rl', 'wheel_rr'];

const hasWheels = lap => WHEELS.some(key => key in lap.ch);

/** Wheel speed over car speed at sample i, or a dash when either is missing or the car is slow. */
function slip(lap, wheelKey, i) {
  const wheelSpeed = lap.ch[wheelKey]?.[i];
  const carSpeed = lap.ch.speed?.[i];
  if (wheelSpeed == null || carSpeed == null || carSpeed < SLIP_MIN_KMH) return '—';

  return (wheelSpeed / carSpeed).toFixed(2);
}

/** Slip of a pair of wheels as "left/right", or a dash for a lap without wheel speeds. */
function slipPairHtml(lap, leftKey, rightKey, i) {
  if (!hasWheels(lap)) return '—';

  const left = slip(lap, leftKey, i);
  const right = slip(lap, rightKey, i);
  return `<span class="sm">${left}/${right}</span>`;
}

function fmtGear(gear) {
  if (gear < 0) return 'R';
  if (gear === 0) return 'N';
  return String(gear);
}

/** A value with an optional unit after it; `big` for the large figures. */
function num(value, unit, big) {
  const cls = big ? 'big' : '';
  const unitHtml = unit ? `<span class="u">${unit}</span>` : '';
  return `<span class="${cls}">${value}</span>${unitHtml}`;
}

const percent = fraction => num(Math.round(fraction * 100), '%');

/** The lap's delta to the reference at sample i, coloured by sign; "ref" for the reference. */
function deltaHtml(lap, i) {
  if (lap.isRef) return '<span class="u">ref</span>';

  const delta = lap.delta ? lap.delta[i] : null;
  if (delta == null) return '—';

  const cls = delta > 0 ? 'pos' : 'neg';
  return `<span class="${cls}">${fmtDelta(delta)}</span><span class="u">s</span>`;
}

/** A lap's column header: its colour swatch and name. */
function lapHeaderHtml(lap, withDate) {
  const swatch = `<span class="sw" style="background:${lap.color}"></span>`;
  const name = escapeHtml(lapLabel(lap.meta, withDate));
  return `<span class="hd">${swatch} ${name}</span>`;
}

/** The cursor position: whole metres in Distance mode, "m:ss.s" in Time mode. */
export function fmtCursorX(x, mode) {
  if (mode === 'dist') return `${Math.round(x)} m`;

  const minutes = Math.floor(x / 60);
  const seconds = (x - minutes * 60).toFixed(1).padStart(4, '0');
  return `${minutes}:${seconds}`;
}

/** "Lap 7", or with withDate "Lap 7 · 4 Dec" (the session's date) to tell sessions apart. */
export function lapLabel(lap, withDate) {
  const label = `Lap ${lap.lap_number}`;
  if (!withDate) return label;

  const sessionHeader = fmtSessionHeader(lap.session_started);
  const date = sessionHeader.split(' · ')[0];
  return `${label} · ${date}`;
}

/** plotted: from plots.laps(); idx: {lapId: sample index} or null when there is no cursor. */
export function readoutHtml(plotted, idx) {
  if (!plotted.length) return '<span class="none">Tick a lap to read its values.</span>';
  if (!idx) return '<span class="none">Hover the plots or the map to read exact values.</span>';

  // laps from more than one session are told apart by their date
  const withDate = new Set(plotted.map(lap => lap.meta.session_id)).size > 1;

  /**
   * A label, then cellHtml(lap, sample index) for each lap. With a channel `key`, the row is left
   * out when no lap has that channel, and a lap without it shows a dash.
   */
  function row(label, cellHtml, key) {
    if (key && !plotted.some(lap => key in lap.ch)) return '';

    const cells = plotted.map(lap => {
      const html = key && !(key in lap.ch) ? '—' : cellHtml(lap, idx[lap.id]);
      return `<span class="v">${html}</span>`;
    });
    return `<span class="k">${label}</span>` + cells.join('');
  }

  // an empty cell above the row labels, then a header per lap
  const headers = '<span></span>' + plotted.map(lap => lapHeaderHtml(lap, withDate)).join('');

  const rows = [
    headers,
    row('Speed', (lap, i) => num(Math.round(lap.ch.speed[i]), 'km/h', true), 'speed'),
    row('Gear', (lap, i) => num(fmtGear(lap.ch.gear[i]), '', true), 'gear'),
    row('Throttle', (lap, i) => percent(lap.ch.throttle[i]), 'throttle'),
    row('Brake', (lap, i) => percent(lap.ch.brake[i]), 'brake'),
    row('Steering', (lap, i) => percent(lap.ch.steer[i]), 'steer'),
    row('RPM', (lap, i) => num(Math.round(lap.ch.rpm[i]), ''), 'rpm'),
  ];

  if (plotted.some(hasWheels)) {
    rows.push(row('Slip front', (lap, i) => slipPairHtml(lap, 'wheel_fl', 'wheel_fr', i)));
    rows.push(row('Slip rear', (lap, i) => slipPairHtml(lap, 'wheel_rl', 'wheel_rr', i)));
  }

  rows.push(row('Delta', deltaHtml));
  return rows.join('');
}

export function renderReadout(els, plotted, idx) {
  const html = readoutHtml(plotted, idx);
  for (const el of els) {
    el.style.setProperty('--cols', Math.max(1, plotted.length));
    el.innerHTML = html;
  }
}
